from __future__ import annotations

import asyncio
import json
import re

import ollama
from qdrant_client.models import FieldCondition, Filter, MatchValue

from src.mimir.prompts import MIMIR_SYSTEM, MNEMOSYNE_SYSTEM
from src.mnemosyne.client import _get_client, get_memory_collection, log_audit_event, write_emergency
from src.mnemosyne.memory import get_base_memories, retrieve_memories, write_memory

_MODEL = "llama3.1:8b"

_COMPRESSION_SYSTEM = (
    "You are a memory compression assistant. "
    "Given a list of memories from a session, compress them into a single coherent summary "
    "that preserves the most important facts, decisions, and context. "
    "Be concise but complete. Do not add information not present in the memories."
)

_VALID_CATEGORIES = {
    "identity", "preference", "belief", "decision",
    "project_goal", "event_historical", "observation", "transient",
}

_CONFIDENCE_PATTERN = re.compile(
    r'\[confidence:\s*(high|medium|low)\]\s*$',
    re.IGNORECASE | re.MULTILINE,
)

_CONFIDENCE_TO_FLOAT = {"high": 0.9, "medium": 0.6, "low": 0.3}

_TRIVIAL_PHRASES = {
    # Acknowledgements
    "ok", "okay", "k", "thanks", "thank you", "sure", "got it", "yes", "no",
    "tell me more", "go on", "continue", "great", "cool", "interesting",
    "alright", "sounds good", "perfect", "nice", "good", "understood",
    "i see", "makes sense", "right", "yep", "nope", "yup",
    # Greetings and social filler
    "hi", "hello", "hey", "bye", "goodbye", "good morning", "good afternoon",
    "good evening", "good night", "see you", "see you later", "take care",
    "how are you", "how're you", "how are you doing", "how're you doing",
    "how's it going", "how have you been", "how are you today",
    "how're you today", "what's up", "whats up",
}

# Greeting + name prefixes to strip before gate check (e.g. "Hi Rostrom, ...")
_GREETING_PREFIX = re.compile(
    r'^(hi|hello|hey|good morning|good afternoon|good evening)\s+\w+[\s,]+',
    re.IGNORECASE,
)

_async_client = ollama.AsyncClient()

# Holds references to background tasks so they are not GC'd before completion
_retained_tasks: set[asyncio.Task] = set()

# Tracks pending write tasks per session so close_session() can await them
_pending_writes: dict[str, list[asyncio.Task]] = {}


def _register_write_task(session_id: str, task: asyncio.Task) -> None:
    _pending_writes.setdefault(session_id, []).append(task)

    def _deregister(t: asyncio.Task) -> None:
        try:
            _pending_writes[session_id].remove(t)
            if not _pending_writes[session_id]:
                del _pending_writes[session_id]
        except (KeyError, ValueError):
            pass

    task.add_done_callback(_deregister)


# ---------------------------------------------------------------------------
# Ollama retry helper
# ---------------------------------------------------------------------------

async def _ollama_chat(messages: list[dict], stream: bool = False, max_retries: int = 3):
    """Call Ollama with automatic retry on failure.

    No timeout is imposed — each attempt runs until Ollama responds or raises.
    The backoff sleep only fires between attempts after a failure.
    """
    for attempt in range(max_retries):
        try:
            return await _async_client.chat(model=_MODEL, messages=messages, stream=stream)
        except Exception:
            if attempt == max_retries - 1:
                raise
            # Backoff between retry attempts (not a call timeout)
            await asyncio.sleep(attempt + 1)


# ---------------------------------------------------------------------------
# Compression (used by session.py)
# ---------------------------------------------------------------------------

async def compress_to_episodic(memories: list[dict]) -> str:
    numbered = "\n".join(
        f"{i + 1}. {m['content']}" for i, m in enumerate(memories)
    )
    prompt = f"Compress these memories into a single summary:\n\n{numbered}"
    response = await _ollama_chat(
        messages=[
            {"role": "system", "content": _COMPRESSION_SYSTEM},
            {"role": "user", "content": prompt},
        ],
    )
    return response.message.content


# ---------------------------------------------------------------------------
# Confidence tag (pure — stays sync)
# ---------------------------------------------------------------------------

def strip_confidence(text: str) -> tuple[str, str]:
    match = _CONFIDENCE_PATTERN.search(text)
    if match:
        return text[:match.start()].rstrip(), match.group(1).lower()
    return text.rstrip(), "medium"


# ---------------------------------------------------------------------------
# Retrieval gate (pure — stays sync)
# ---------------------------------------------------------------------------

def retrieval_gate(user_input: str) -> bool:
    cleaned = user_input.strip().lower().rstrip("!.,?")
    # Strip greeting+name prefix before evaluating (e.g. "Hi Rostrom, how are you?" → "how are you?")
    cleaned = _GREETING_PREFIX.sub("", cleaned).strip().rstrip("!.,?")
    if cleaned in _TRIVIAL_PHRASES:
        return False
    return len(cleaned.split()) >= 3


# ---------------------------------------------------------------------------
# Mnemosyne role
# ---------------------------------------------------------------------------

def mnemosyne_quality_gate(content: str) -> bool:
    cleaned = content.strip().lower().rstrip("!.,?")
    if cleaned in _TRIVIAL_PHRASES:
        return False
    return len(cleaned.split()) >= 4


async def mnemosyne_classify(content: str, session_id: str) -> dict:
    defaults: dict = {
        "category": "observation",
        "event_date": None,
        "is_base": False,
        "is_permanent": False,
    }
    try:
        response = await _ollama_chat(
            messages=[
                {"role": "system", "content": MNEMOSYNE_SYSTEM},
                {"role": "user", "content": f"Classify this memory:\n\n{content}"},
            ],
        )
        raw = response.message.content
        match = re.search(r'\{[^{}]*\}', raw, re.DOTALL)
        if match:
            data = json.loads(match.group())
            cat = data.get("category", "observation")
            return {
                "category": cat if cat in _VALID_CATEGORIES else "observation",
                "event_date": data.get("event_date") or None,
                "is_base": bool(data.get("is_base", False)),
                "is_permanent": bool(data.get("is_permanent", False)),
            }
    except Exception:
        # Ollama unreachable after retries — fall back to defaults, always write the memory
        log_audit_event(
            "error.ollama", session_id, "mnemosyne",
            "mnemosyne_classify failed after retries — using defaults",
            {"retry_count": 3},
        )
    return dict(defaults)


async def _backfill_tags(session_id: str, domain_tag: str, exclude_id: str) -> None:
    client = _get_client()
    collection = get_memory_collection()
    points, _ = client.scroll(
        collection_name=collection,
        scroll_filter=Filter(must=[
            FieldCondition(key="session_id", match=MatchValue(value=session_id)),
            FieldCondition(key="tier", match=MatchValue(value="working")),
        ]),
        limit=100,
        with_payload=True,
    )
    for p in points:
        pid = str(p.id)
        if pid != exclude_id and p.payload.get("tags") == []:
            client.set_payload(
                collection_name=collection,
                payload={"tags": [domain_tag]},
                points=[pid],
            )


async def mnemosyne_write_sequence(
    content: str,
    session_id: str,
    confidence: float,
    domain_tag: str | None = None,
) -> None:
    try:
        if not mnemosyne_quality_gate(content):
            log_audit_event(
                "memory.write.rejected", session_id, "mnemosyne",
                f"Quality gate rejected: {content[:80]}",
                {"reason": "trivial_content"},
            )
            return

        classification = await mnemosyne_classify(content, session_id)
        tags = [domain_tag] if domain_tag else []

        try:
            memory_id = await write_memory(
                content=content,
                memory_type="explicit",
                session_id=session_id,
                source="user_input",
                confidence=confidence,
                tier="working",
                category=classification["category"],
                event_date=classification.get("event_date"),
                is_base=classification.get("is_base", False),
                is_permanent=classification.get("is_permanent", False),
                tags=tags,
            )
        except Exception as e:
            path = write_emergency(content, session_id)
            log_audit_event(
                "error.qdrant", session_id, "mnemosyne",
                f"write_memory failed: {e}",
            )
            log_audit_event(
                "error.emergency_write", session_id, "mnemosyne",
                f"Content saved to emergency folder: {path}",
                {"file_path": path},
            )
            return

        log_audit_event(
            "memory.write.success", session_id, "mnemosyne",
            f"Memory written: {content[:80]}",
            {"memory_id": memory_id},
        )

        if domain_tag:
            await _backfill_tags(session_id, domain_tag, memory_id)

    except Exception as e:
        try:
            log_audit_event(
                "error.qdrant", session_id, "mnemosyne",
                f"mnemosyne_write_sequence unexpected error: {e}",
            )
        except Exception:
            pass  # SQLite also failed — nothing left to do


async def mnemosyne_correction_sequence(
    content: str,
    session_id: str,
    supersedes: str | None = None,
) -> str:
    try:
        memory_id = await write_memory(
            content=content,
            memory_type="validated",
            session_id=session_id,
            source="user_correction",
            confidence=1.0,
            tier="working",
            superseded_from=supersedes,
        )
        log_audit_event(
            "memory.correction", session_id, "user",
            f"User correction written: {content[:80]}",
            {"memory_id": memory_id, "supersedes": supersedes},
        )
        return memory_id
    except Exception as e:
        path = write_emergency(content, session_id)
        log_audit_event(
            "error.qdrant", session_id, "mnemosyne",
            f"mnemosyne_correction_sequence write failed: {e}",
        )
        log_audit_event(
            "error.emergency_write", session_id, "mnemosyne",
            f"Correction saved to emergency folder: {path}",
            {"file_path": path},
        )
        raise


# ---------------------------------------------------------------------------
# Mimir role
# ---------------------------------------------------------------------------

def _proactive_surface_check(
    retrieved: list[dict],
    current_session_id: str,
) -> list[dict]:
    """Pure function — filters retrieved memories for proactive surfacing.

    Qualifies when relevance_score > 0.60 AND from a different session.
    Reason is generated from memory metadata — no second LLM call.
    """
    results = []
    for m in retrieved:
        if m["relevance_score"] > 0.6 and m["session_id"] != current_session_id:
            date_str = m["created_at"][:10] if m.get("created_at") else "unknown date"
            results.append({
                "content": m["content"],
                "memory_id": m["memory_id"],
                "session_id": m["session_id"],
                "created_at": m["created_at"],
                "reason": (
                    f"Recalled from a previous session ({date_str}) — "
                    f"{m.get('category', 'observation')} memory "
                    f"(relevance: {m['relevance_score']:.2f})"
                ),
            })
    return results


def _build_mimir_messages(
    base_memories: list[dict],
    retrieved: list[dict],
    user_input: str,
) -> list[dict]:
    context_parts = []

    if base_memories:
        context_parts.append("Standing context (always present):")
        for m in base_memories:
            context_parts.append(f"- {m['content']}")

    if retrieved:
        context_parts.append("\nRetrieved memories:")
        for m in retrieved:
            context_parts.append(
                f"- [{m['category']}] {m['content']} (relevance: {m['relevance_score']:.2f})"
            )

    system = MIMIR_SYSTEM
    if context_parts:
        system = system + "\n\n" + "\n".join(context_parts)

    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user_input},
    ]


async def mimir_turn_stream(
    user_input: str,
    session_id: str,
    domain_tag: str | None = None,
):
    """Async generator yielding SSE-formatted strings for Janus.

    Events (in order): working?, token*, proactive*, done
    All data fields are JSON-encoded so special characters are safe.
    """
    base_memories = await get_base_memories()
    retrieved: list[dict] = []

    if retrieval_gate(user_input):
        yield 'event: working\ndata: {"message": "Checking memory..."}\n\n'
        retrieved = await retrieve_memories(
            query=user_input,
            top_k=5,
            memory_tiers=["episodic"],
            exclude_session=session_id,
            session_domain_tag=domain_tag,
        )
        if not retrieved or retrieved[0]["relevance_score"] < 0.4:
            retrieved = await retrieve_memories(
                query=user_input,
                top_k=5,
                memory_tiers=["episodic"],
                exclude_session=session_id,
                session_domain_tag=domain_tag,
                include_archived=True,
            )

    messages = _build_mimir_messages(base_memories, retrieved, user_input)
    chunks: list[str] = []

    try:
        stream = await _ollama_chat(messages, stream=True)
        async for chunk in stream:
            text = chunk.message.content
            chunks.append(text)
            yield f"event: token\ndata: {json.dumps({'text': text})}\n\n"
    except Exception as e:
        log_audit_event(
            "error.ollama", session_id, "mimir",
            f"mimir_turn_stream generation failed: {e}",
            {"retry_count": 3},
        )
        fallback = "I'm having trouble connecting to my reasoning engine. Please try again."
        yield f"event: token\ndata: {json.dumps({'text': fallback})}\n\n"
        yield f"event: done\ndata: {json.dumps({'confidence': 'low'})}\n\n"
        return

    raw_response = "".join(chunks)
    _, confidence = strip_confidence(raw_response)

    proactive_surface = _proactive_surface_check(retrieved, session_id)
    for entry in proactive_surface:
        yield f"event: proactive\ndata: {json.dumps(entry)}\n\n"

    yield f"event: done\ndata: {json.dumps({'confidence': confidence})}\n\n"

    confidence_float = _CONFIDENCE_TO_FLOAT.get(confidence, 0.6)
    task = asyncio.create_task(
        mnemosyne_write_sequence(user_input, session_id, confidence_float, domain_tag)
    )
    _retained_tasks.add(task)
    task.add_done_callback(_retained_tasks.discard)
    _register_write_task(session_id, task)


async def mimir_turn(
    user_input: str,
    session_id: str,
    domain_tag: str | None = None,
) -> dict:
    base_memories = await get_base_memories()
    retrieved: list[dict] = []

    if retrieval_gate(user_input):
        retrieved = await retrieve_memories(
            query=user_input,
            top_k=5,
            memory_tiers=["episodic"],
            exclude_session=session_id,
            session_domain_tag=domain_tag,
        )
        if not retrieved or retrieved[0]["relevance_score"] < 0.4:
            retrieved = await retrieve_memories(
                query=user_input,
                top_k=5,
                memory_tiers=["episodic"],
                exclude_session=session_id,
                session_domain_tag=domain_tag,
                include_archived=True,
            )

    messages = _build_mimir_messages(base_memories, retrieved, user_input)

    try:
        stream = await _ollama_chat(messages, stream=True)
        chunks = []
        async for chunk in stream:
            chunks.append(chunk.message.content)
        raw_response = "".join(chunks)
    except Exception as e:
        log_audit_event(
            "error.ollama", session_id, "mimir",
            f"mimir_turn generation failed after retries: {e}",
            {"retry_count": 3},
        )
        return {
            "response": "I'm having trouble connecting to my reasoning engine. Please try again.",
            "confidence": "low",
            "proactive_surface": [],
            "retrieved_memories": [],
        }

    response, confidence = strip_confidence(raw_response)

    proactive_surface = _proactive_surface_check(retrieved, session_id)

    confidence_float = _CONFIDENCE_TO_FLOAT.get(confidence, 0.6)
    task = asyncio.create_task(
        mnemosyne_write_sequence(user_input, session_id, confidence_float, domain_tag)
    )
    _retained_tasks.add(task)
    task.add_done_callback(_retained_tasks.discard)
    _register_write_task(session_id, task)

    return {
        "response": response,
        "confidence": confidence,
        "proactive_surface": proactive_surface,
        "retrieved_memories": retrieved,
    }

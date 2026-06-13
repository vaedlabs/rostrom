from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone

import tiktoken
from qdrant_client.models import FieldCondition, Filter, MatchValue

from src.mimir.reasoning import compress_to_episodic, _pending_writes
from src.mnemosyne.client import _get_client, get_audit_db, get_memory_collection
from src.mnemosyne.memory import write_memory

_ENCODING = tiktoken.get_encoding("cl100k_base")


def open_session() -> str:
    return str(uuid.uuid4())


def _count_tokens(texts: list[str]) -> int:
    return sum(len(_ENCODING.encode(t)) for t in texts)


def _promote_straggler_working_memories(client, collection: str, session_id: str) -> None:
    """Catch working memories written concurrently during close (background task race)."""
    stragglers, _ = client.scroll(
        collection_name=collection,
        scroll_filter=Filter(must=[
            FieldCondition(key="session_id", match=MatchValue(value=session_id)),
            FieldCondition(key="tier", match=MatchValue(value="working")),
        ]),
        limit=100,
        with_payload=False,
    )
    for p in stragglers:
        client.set_payload(
            collection_name=collection,
            payload={"tier": "episodic"},
            points=[str(p.id)],
        )


async def close_session(session_id: str) -> str | None:
    # Await any in-flight write tasks for this session before touching the store
    pending = list(_pending_writes.get(session_id, []))
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)

    client = _get_client()
    collection = get_memory_collection()

    conn = get_audit_db()
    conn.execute(
        "INSERT INTO audit_events VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            str(uuid.uuid4()),
            "session.close",
            datetime.now(timezone.utc).isoformat(),
            session_id,
            "janus",
            f"Session {session_id} closed",
            None,
        ),
    )
    conn.commit()
    conn.close()

    # Fetch ALL working memories — permanent and non-permanent
    points, _ = client.scroll(
        collection_name=collection,
        scroll_filter=Filter(must=[
            FieldCondition(key="session_id", match=MatchValue(value=session_id)),
            FieldCondition(key="tier", match=MatchValue(value="working")),
        ]),
        limit=1000,
        with_payload=True,
    )

    if not points:
        return None

    permanent = [(str(p.id), p.payload) for p in points if p.payload.get("is_permanent", False)]
    non_permanent = [(str(p.id), p.payload) for p in points if not p.payload.get("is_permanent", False)]

    # Permanent memories always go to episodic — excluded from threshold and compression
    for pid, _ in permanent:
        client.set_payload(
            collection_name=collection,
            payload={"tier": "episodic"},
            points=[pid],
        )

    if not non_permanent:
        return None

    non_permanent_ids = [pid for pid, _ in non_permanent]
    non_permanent_memories = [payload for _, payload in non_permanent]
    token_count = _count_tokens([m["content"] for m in non_permanent_memories])

    if token_count < 1000:
        for mid in non_permanent_ids:
            client.set_payload(
                collection_name=collection,
                payload={"tier": "episodic"},
                points=[mid],
            )
        _promote_straggler_working_memories(client, collection, session_id)
        return None

    compressed = await compress_to_episodic(non_permanent_memories)
    episodic_id = await write_memory(
        content=compressed,
        memory_type="explicit",
        session_id=session_id,
        source="user_input",
        confidence=1.0,
        tier="episodic",
    )

    for mid in non_permanent_ids:
        client.set_payload(
            collection_name=collection,
            payload={"tier": "archived"},
            points=[mid],
        )

    conn = get_audit_db()
    conn.execute(
        "INSERT INTO audit_events VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            str(uuid.uuid4()),
            "session.compress",
            datetime.now(timezone.utc).isoformat(),
            session_id,
            "mimir",
            f"Session {session_id} compressed {len(non_permanent_memories)} working memories to episodic",
            json.dumps({"memory_ids": non_permanent_ids, "episodic_memory_id": episodic_id}),
        ),
    )
    conn.commit()
    conn.close()

    _promote_straggler_working_memories(client, collection, session_id)
    return episodic_id

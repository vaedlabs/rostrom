from __future__ import annotations

import asyncio
import math
import uuid
from datetime import datetime, timezone

from qdrant_client.models import (
    FieldCondition,
    Filter,
    IsNullCondition,
    MatchAny,
    MatchValue,
    PayloadField,
    PointStruct,
)

from src.mimir.embeddings import embed
from src.mnemosyne.client import _get_client, get_memory_collection

_LAMBDA: dict[str, float] = {
    "identity": 0.001,
    "preference": 0.005,
    "belief": 0.005,
    "decision": 0.02,
    "project_goal": 0.03,
    "event_historical": 0.008,
    "observation": 0.05,
    "transient": 0.5,
}

# Holds references to fire-and-forget tasks so they are not GC'd before completion
_retained_tasks: set[asyncio.Task] = set()


async def write_memory(
    content: str,
    memory_type: str,
    session_id: str,
    source: str,
    confidence: float,
    tier: str = "working",
    is_base: bool = False,
    is_permanent: bool = False,
    category: str = "observation",
    tags: list | None = None,
    access_count: int = 0,
    last_accessed_at: str | None = None,
    event_date: str | None = None,
    valid_until: str | None = None,
    superseded_from: str | None = None,
) -> str:
    memory_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    if tags is None:
        tags = []

    vector = await embed(content, task_type="search_document")

    _get_client().upsert(
        collection_name=get_memory_collection(),
        points=[
            PointStruct(
                id=memory_id,
                vector=vector,
                payload={
                    "content": content,
                    "memory_id": memory_id,
                    "session_id": session_id,
                    "type": memory_type,
                    "source": source,
                    "confidence": confidence,
                    "created_at": created_at,
                    "tier": tier,
                    "is_base": is_base,
                    "is_permanent": is_permanent,
                    "category": category,
                    "tags": tags,
                    "access_count": access_count,
                    "last_accessed_at": last_accessed_at,
                    "event_date": event_date,
                    "valid_until": valid_until,
                    "superseded_from": superseded_from,
                },
            )
        ],
    )
    return memory_id


async def _update_access_stats(memory_ids: list[str], now_iso: str) -> None:
    """Fire-and-forget: increment access_count and set last_accessed_at."""
    try:
        client = _get_client()
        collection = get_memory_collection()
        for mid in memory_ids:
            result = client.retrieve(
                collection_name=collection,
                ids=[mid],
                with_payload=True,
            )
            if result:
                current = result[0].payload.get("access_count", 0)
                client.set_payload(
                    collection_name=collection,
                    payload={"access_count": current + 1, "last_accessed_at": now_iso},
                    points=[mid],
                )
    except Exception:
        pass  # Best-effort — losing an access count increment is acceptable


async def retrieve_memories(
    query: str,
    top_k: int = 5,
    memory_tiers: list | None = None,
    exclude_session: str | None = None,
    session_domain_tag: str | None = None,
    include_archived: bool = False,
) -> list[dict]:
    if memory_tiers is None:
        memory_tiers = ["episodic"]

    tiers = list(memory_tiers)
    if include_archived and "archived" not in tiers:
        tiers.append("archived")

    vector = await embed(query, task_type="search_query")

    must = [
        FieldCondition(key="tier", match=MatchAny(any=tiers)),
        IsNullCondition(is_null=PayloadField(key="valid_until")),
    ]
    must_not = (
        [FieldCondition(key="session_id", match=MatchValue(value=exclude_session))]
        if exclude_session
        else None
    )

    client = _get_client()
    collection = get_memory_collection()

    def _search(extra_must=None, extra_must_not=None):
        m = must + (extra_must or [])
        mn = (must_not or []) + (extra_must_not or [])
        return client.query_points(
            collection_name=collection,
            query=vector,
            query_filter=Filter(must=m, must_not=mn or None),
            limit=top_k * 2,
            with_payload=True,
        ).points

    if session_domain_tag:
        domain_tag_filter = [FieldCondition(key="tags", match=MatchAny(any=[session_domain_tag]))]
        candidates = (
            [(p, True) for p in _search(extra_must=domain_tag_filter)]
            + [(p, False) for p in _search(extra_must_not=domain_tag_filter)]
        )
    else:
        candidates = [(p, False) for p in _search()]

    now = datetime.now(timezone.utc)
    processed = []
    seen: set[str] = set()

    for point, is_domain in candidates:
        pid = str(point.id)
        if pid in seen:
            continue
        seen.add(pid)

        if point.score < 0.35:
            continue

        payload = point.payload
        time_base = payload.get("event_date") or payload["created_at"]
        age_days = (now - datetime.fromisoformat(time_base)).days
        lam = _LAMBDA.get(payload.get("category", "observation"), 0.05)
        access_count = payload.get("access_count", 0)
        decay_score = math.exp(-lam * age_days / (1 + math.log(1 + access_count)))

        final_score = point.score * decay_score
        if is_domain:
            final_score = min(1.0, final_score * 1.2)

        processed.append({
            "content": payload.get("content", ""),
            "type": payload.get("type", ""),
            "confidence": payload.get("confidence", 0.0),
            "session_id": payload.get("session_id", ""),
            "created_at": payload.get("created_at", ""),
            "tier": payload.get("tier", ""),
            "memory_id": pid,
            "relevance_score": final_score,
            "cosine_score": point.score,
            "category": payload.get("category", ""),
            "tags": payload.get("tags", []),
            "event_date": payload.get("event_date"),
            "access_count": access_count,
        })

    top_results = sorted(processed, key=lambda r: r["relevance_score"], reverse=True)[:top_k]

    # Fire-and-forget access stat update with reference retention
    if top_results:
        now_iso = now.isoformat()
        task = asyncio.create_task(
            _update_access_stats([r["memory_id"] for r in top_results], now_iso)
        )
        _retained_tasks.add(task)
        task.add_done_callback(_retained_tasks.discard)

    return top_results


async def get_base_memories() -> list[dict]:
    client = _get_client()
    points, _ = client.scroll(
        collection_name=get_memory_collection(),
        scroll_filter=Filter(must=[
            FieldCondition(key="tier", match=MatchValue(value="episodic")),
            FieldCondition(key="is_base", match=MatchValue(value=True)),
            IsNullCondition(is_null=PayloadField(key="valid_until")),
        ]),
        limit=100,
        with_payload=True,
    )
    return [p.payload for p in points]

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone, timedelta

import pytest
from qdrant_client.models import PointStruct

import src.mnemosyne.memory as memory_module
from src.mnemosyne.client import _get_client, get_memory_collection
from src.mnemosyne.memory import retrieve_memories


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _unit(pos: int) -> list[float]:
    v = [0.0] * 768
    v[pos] = 1.0
    return v


def _norm(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


def _default_payload(memory_id: str, **overrides) -> dict:
    payload = {
        "content": "test content",
        "memory_id": memory_id,
        "session_id": "session-a",
        "type": "explicit",
        "source": "user_input",
        "confidence": 0.9,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "tier": "episodic",
        "is_base": False,
        "is_permanent": False,
        "category": "observation",
        "tags": [],
        "access_count": 0,
        "last_accessed_at": None,
        "event_date": None,
        "valid_until": None,
        "superseded_from": None,
    }
    payload.update(overrides)
    payload["memory_id"] = memory_id
    return payload


def _insert(vector: list[float], **payload_overrides) -> str:
    memory_id = str(uuid.uuid4())
    _get_client().upsert(
        collection_name=get_memory_collection(),
        points=[PointStruct(
            id=memory_id,
            vector=vector,
            payload=_default_payload(memory_id, **payload_overrides),
        )],
    )
    return memory_id


def _async_mock_embed(query_vector: list[float]):
    async def _embed(text, **kw):
        return query_vector
    return _embed


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

async def test_correct_top_result(storage_paths, monkeypatch):
    query_vec = _unit(0)
    monkeypatch.setattr(memory_module, "embed", _async_mock_embed(query_vec))

    target_id = _insert(_unit(0), content="cats are great")
    _insert(_unit(1), content="unrelated topic A")
    _insert(_unit(2), content="unrelated topic B")

    results = await retrieve_memories("cats", memory_tiers=["episodic"])

    assert results[0]["memory_id"] == target_id
    assert results[0]["content"] == "cats are great"


async def test_top_k_respected(storage_paths, monkeypatch):
    query_vec = _unit(0)
    monkeypatch.setattr(memory_module, "embed", _async_mock_embed(query_vec))

    for i in range(10):
        _insert(_unit(0), content=f"memory {i}")

    results = await retrieve_memories("query", top_k=3, memory_tiers=["episodic"])
    assert len(results) == 3


async def test_tier_filter_excludes_working(storage_paths, monkeypatch):
    query_vec = _unit(0)
    monkeypatch.setattr(memory_module, "embed", _async_mock_embed(query_vec))

    working_id = _insert(_unit(0), tier="working", content="working memory")
    episodic_id = _insert(_unit(0), tier="episodic", content="episodic memory")

    results = await retrieve_memories("query", memory_tiers=["episodic"])
    ids = {r["memory_id"] for r in results}

    assert episodic_id in ids
    assert working_id not in ids


async def test_exclude_archived_by_default(storage_paths, monkeypatch):
    query_vec = _unit(0)
    monkeypatch.setattr(memory_module, "embed", _async_mock_embed(query_vec))

    archived_id = _insert(_unit(0), tier="archived", content="archived memory")
    episodic_id = _insert(_unit(0), tier="episodic", content="episodic memory")

    results = await retrieve_memories("query", memory_tiers=["episodic"])
    ids = {r["memory_id"] for r in results}

    assert episodic_id in ids
    assert archived_id not in ids


async def test_include_archived(storage_paths, monkeypatch):
    query_vec = _unit(0)
    monkeypatch.setattr(memory_module, "embed", _async_mock_embed(query_vec))

    archived_id = _insert(_unit(0), tier="archived", content="archived memory")

    results = await retrieve_memories("query", memory_tiers=["episodic"], include_archived=True)
    ids = {r["memory_id"] for r in results}

    assert archived_id in ids


async def test_exclude_session(storage_paths, monkeypatch):
    query_vec = _unit(0)
    monkeypatch.setattr(memory_module, "embed", _async_mock_embed(query_vec))

    current_id = _insert(_unit(0), session_id="current", content="current session memory")
    other_id = _insert(_unit(0), session_id="other", content="other session memory")

    results = await retrieve_memories("query", memory_tiers=["episodic"], exclude_session="current")
    ids = {r["memory_id"] for r in results}

    assert other_id in ids
    assert current_id not in ids


async def test_domain_boost_elevates_tagged_memory(storage_paths, monkeypatch):
    query_vec = _norm([0.7 if i == 0 else 0.8 if i == 1 else 0.0 for i in range(768)])
    monkeypatch.setattr(memory_module, "embed", _async_mock_embed(query_vec))

    a_id = _insert(_unit(0), tags=["development"], content="tagged memory")
    b_id = _insert(_unit(1), tags=[], content="untagged memory")

    results = await retrieve_memories(
        "query",
        memory_tiers=["episodic"],
        session_domain_tag="development",
    )

    assert results[0]["memory_id"] == a_id
    assert results[1]["memory_id"] == b_id


async def test_decay_ranking_penalises_old_transient(storage_paths, monkeypatch):
    query_vec = _unit(0)
    monkeypatch.setattr(memory_module, "embed", _async_mock_embed(query_vec))

    fresh_id = _insert(_unit(0), category="observation", content="fresh memory")

    old_date = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()
    stale_id = _insert(
        _unit(0),
        category="transient",
        created_at=old_date,
        content="stale transient memory",
    )

    results = await retrieve_memories("query", memory_tiers=["episodic"])
    ids = [r["memory_id"] for r in results]

    assert ids.index(fresh_id) < ids.index(stale_id)

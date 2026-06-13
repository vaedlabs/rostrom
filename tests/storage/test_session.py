from __future__ import annotations

import json
import uuid

import src.mnemosyne.session as session_module
import src.mnemosyne.memory as memory_module
from src.mnemosyne.client import _get_client, get_audit_db, get_memory_collection, init_storage
from src.mnemosyne.memory import write_memory
from src.mnemosyne.session import open_session, close_session


async def _write_working(session_id: str, content: str = "short memory") -> str:
    return await write_memory(
        content=content,
        memory_type="explicit",
        session_id=session_id,
        source="user_input",
        confidence=0.9,
        tier="working",
    )


def _payload(memory_id: str) -> dict:
    results = _get_client().retrieve(
        collection_name=get_memory_collection(),
        ids=[memory_id],
        with_payload=True,
    )
    return results[0].payload


# ---------------------------------------------------------------------------


def test_open_session_returns_uuid(storage_paths):
    session_id = open_session()
    assert isinstance(session_id, str)
    uuid.UUID(session_id)


async def test_close_below_threshold_promotes_to_episodic(storage_paths, async_fake_embed, monkeypatch):
    init_storage()
    monkeypatch.setattr(memory_module, "embed", async_fake_embed)
    sid = open_session()
    ids = [await _write_working(sid, f"memory {i}") for i in range(3)]

    await close_session(sid)

    for mid in ids:
        assert _payload(mid)["tier"] == "episodic"


async def test_close_below_threshold_returns_none(storage_paths, async_fake_embed, monkeypatch):
    init_storage()
    monkeypatch.setattr(memory_module, "embed", async_fake_embed)
    sid = open_session()
    await _write_working(sid)

    result = await close_session(sid)
    assert result is None


async def test_close_promotes_permanent_to_episodic(storage_paths, async_fake_embed, monkeypatch):
    """Permanent memories are always promoted to episodic — excluded from threshold, never archived."""
    init_storage()
    monkeypatch.setattr(memory_module, "embed", async_fake_embed)
    sid = open_session()

    permanent_id = await write_memory(
        content="permanent fact",
        memory_type="explicit",
        session_id=sid,
        source="user_input",
        confidence=1.0,
        tier="working",
        is_permanent=True,
    )
    normal_id = await _write_working(sid, "normal memory")

    monkeypatch.setattr(session_module, "_count_tokens", lambda texts: sum(len(t) for t in texts))

    await close_session(sid)

    assert _payload(permanent_id)["tier"] == "episodic"
    assert _payload(normal_id)["tier"] == "episodic"


async def test_close_above_threshold_permanent_not_archived(storage_paths, async_fake_embed, monkeypatch):
    """Permanent memories go to episodic even when non-permanent memories are compressed and archived."""
    init_storage()
    monkeypatch.setattr(memory_module, "embed", async_fake_embed)
    monkeypatch.setattr(session_module, "_count_tokens", lambda texts: 1001)

    async def fake_compress(mems):
        return "compressed summary"
    monkeypatch.setattr(session_module, "compress_to_episodic", fake_compress)

    sid = open_session()
    permanent_id = await write_memory(
        content="permanent fact",
        memory_type="explicit",
        session_id=sid,
        source="user_input",
        confidence=1.0,
        tier="working",
        is_permanent=True,
    )
    await _write_working(sid, "normal memory A")
    await _write_working(sid, "normal memory B")

    await close_session(sid)

    assert _payload(permanent_id)["tier"] == "episodic"


async def test_close_above_threshold_writes_episodic(storage_paths, async_fake_embed, monkeypatch):
    init_storage()
    monkeypatch.setattr(memory_module, "embed", async_fake_embed)
    monkeypatch.setattr(session_module, "_count_tokens", lambda texts: 1001)

    async def fake_compress(mems):
        return "compressed summary"
    monkeypatch.setattr(session_module, "compress_to_episodic", fake_compress)

    sid = open_session()
    await _write_working(sid, "memory A")
    await _write_working(sid, "memory B")

    episodic_id = await close_session(sid)

    assert episodic_id is not None
    assert _payload(episodic_id)["tier"] == "episodic"
    assert _payload(episodic_id)["content"] == "compressed summary"


async def test_close_above_threshold_archives_originals(storage_paths, async_fake_embed, monkeypatch):
    init_storage()
    monkeypatch.setattr(memory_module, "embed", async_fake_embed)
    monkeypatch.setattr(session_module, "_count_tokens", lambda texts: 1001)

    async def fake_compress(mems):
        return "compressed summary"
    monkeypatch.setattr(session_module, "compress_to_episodic", fake_compress)

    sid = open_session()
    ids = [await _write_working(sid, f"memory {i}") for i in range(3)]

    await close_session(sid)

    for mid in ids:
        assert _payload(mid)["tier"] == "archived"


async def test_close_above_threshold_logs_audit_event(storage_paths, async_fake_embed, monkeypatch):
    init_storage()
    monkeypatch.setattr(memory_module, "embed", async_fake_embed)
    monkeypatch.setattr(session_module, "_count_tokens", lambda texts: 1001)

    async def fake_compress(mems):
        return "compressed summary"
    monkeypatch.setattr(session_module, "compress_to_episodic", fake_compress)

    sid = open_session()
    await _write_working(sid, "memory A")
    await _write_working(sid, "memory B")

    await close_session(sid)

    conn = get_audit_db()
    row = conn.execute(
        "SELECT * FROM audit_events WHERE event_type = ? AND session_id = ?",
        ("session.compress", sid),
    ).fetchone()
    conn.close()

    assert row is not None
    payload = json.loads(row["payload"])
    assert "episodic_memory_id" in payload
    assert len(payload["memory_ids"]) == 2

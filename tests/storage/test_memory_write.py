import uuid

import src.mnemosyne.memory as memory_module
from src.mnemosyne.client import _get_client, get_memory_collection
from src.mnemosyne.memory import write_memory

COLLECTION = "rostrom_memory"


async def _write(storage_paths, async_fake_embed, monkeypatch, **overrides):
    monkeypatch.setattr(memory_module, "embed", async_fake_embed)
    defaults = dict(
        content="test content",
        memory_type="explicit",
        session_id="session-123",
        source="user_input",
        confidence=0.9,
    )
    defaults.update(overrides)
    return await write_memory(**defaults)


def _retrieve(memory_id):
    return _get_client().retrieve(
        collection_name=get_memory_collection(),
        ids=[memory_id],
        with_payload=True,
    )


async def test_write_returns_uuid(storage_paths, async_fake_embed, monkeypatch):
    memory_id = await _write(storage_paths, async_fake_embed, monkeypatch)
    assert isinstance(memory_id, str)
    uuid.UUID(memory_id)  # raises ValueError if not a valid UUID


async def test_all_payload_fields_present(storage_paths, async_fake_embed, monkeypatch):
    memory_id = await _write(storage_paths, async_fake_embed, monkeypatch)
    payload = _retrieve(memory_id)[0].payload

    expected = {
        "content", "memory_id", "session_id", "type", "source", "confidence",
        "created_at", "tier", "is_base", "is_permanent", "category",
        "tags", "access_count", "last_accessed_at", "event_date",
        "valid_until", "superseded_from",
    }
    assert expected <= set(payload.keys())


async def test_payload_field_values_correct(storage_paths, async_fake_embed, monkeypatch):
    memory_id = await _write(
        storage_paths, async_fake_embed, monkeypatch,
        content="I prefer dark mode",
        memory_type="explicit",
        session_id="session-abc",
        source="user_input",
        confidence=0.85,
        tier="working",
        is_base=False,
        is_permanent=False,
        category="preference",
        tags=["ui"],
        event_date="2026-05-30",
    )
    payload = _retrieve(memory_id)[0].payload

    assert payload["content"] == "I prefer dark mode"
    assert payload["memory_id"] == memory_id
    assert payload["session_id"] == "session-abc"
    assert payload["type"] == "explicit"
    assert payload["source"] == "user_input"
    assert payload["confidence"] == 0.85
    assert payload["tier"] == "working"
    assert payload["is_base"] is False
    assert payload["is_permanent"] is False
    assert payload["category"] == "preference"
    assert payload["tags"] == ["ui"]
    assert payload["access_count"] == 0
    assert payload["last_accessed_at"] is None
    assert payload["event_date"] == "2026-05-30"
    assert payload["valid_until"] is None
    assert payload["superseded_from"] is None


async def test_default_values(storage_paths, async_fake_embed, monkeypatch):
    memory_id = await _write(storage_paths, async_fake_embed, monkeypatch)
    payload = _retrieve(memory_id)[0].payload

    assert payload["tier"] == "working"
    assert payload["is_base"] is False
    assert payload["is_permanent"] is False
    assert payload["category"] == "observation"
    assert payload["tags"] == []
    assert payload["access_count"] == 0
    assert payload["last_accessed_at"] is None
    assert payload["event_date"] is None
    assert payload["valid_until"] is None
    assert payload["superseded_from"] is None


async def test_persists_across_client_restart(storage_paths, async_fake_embed, monkeypatch):
    import src.mnemosyne.client as client_module

    memory_id = await _write(storage_paths, async_fake_embed, monkeypatch)

    # Close the existing client to release its file lock before resetting the singleton
    _get_client().close()
    monkeypatch.setattr(client_module, "_qdrant_client", None)

    results = _retrieve(memory_id)
    assert len(results) == 1
    assert results[0].payload["memory_id"] == memory_id

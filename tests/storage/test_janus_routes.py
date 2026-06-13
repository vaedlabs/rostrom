"""
Non-SSE route tests for Janus (FastAPI).

The /chat endpoint streams SSE — tested manually via browser.
All other routes are covered here using TestClient (sync interface).
"""
import pytest
from fastapi.testclient import TestClient

import src.mnemosyne.memory as memory_module
from src.janus.app import app


@pytest.fixture
def client(storage_paths, async_fake_embed, monkeypatch):
    monkeypatch.setattr(memory_module, "embed", async_fake_embed)
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# GET /
# ---------------------------------------------------------------------------

def test_index_returns_html(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    assert b"Rostrom" in res.content


# ---------------------------------------------------------------------------
# POST /session/open
# ---------------------------------------------------------------------------

def test_session_open_returns_uuid(client):
    res = client.post("/session/open")
    assert res.status_code == 200
    data = res.json()
    assert "session_id" in data
    sid = data["session_id"]
    # Must be a UUID-shaped string
    assert len(sid) == 36
    assert sid.count("-") == 4


def test_session_open_returns_unique_ids(client):
    id1 = client.post("/session/open").json()["session_id"]
    id2 = client.post("/session/open").json()["session_id"]
    assert id1 != id2


# ---------------------------------------------------------------------------
# POST /session/close
# ---------------------------------------------------------------------------

def test_session_close_empty_session(client):
    sid = client.post("/session/open").json()["session_id"]
    res = client.post("/session/close", json={"session_id": sid})
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["episodic_id"] is None   # no memories → nothing compressed


# ---------------------------------------------------------------------------
# GET /memory/list
# ---------------------------------------------------------------------------

def test_memory_list_empty_session(client):
    sid = client.post("/session/open").json()["session_id"]
    res = client.get(f"/memory/list?session_id={sid}")
    assert res.status_code == 200
    data = res.json()
    assert "memories" in data
    assert isinstance(data["memories"], list)
    assert data["memories"] == []


def test_memory_list_after_correction(client):
    sid = client.post("/session/open").json()["session_id"]
    client.post("/memory/correct", json={"content": "I prefer dark mode interfaces", "session_id": sid})
    res = client.get(f"/memory/list?session_id={sid}")
    assert res.status_code == 200
    memories = res.json()["memories"]
    assert len(memories) == 1
    assert memories[0]["content"] == "I prefer dark mode interfaces"


# ---------------------------------------------------------------------------
# POST /memory/correct
# ---------------------------------------------------------------------------

def test_memory_correct_returns_memory_id(client):
    sid = client.post("/session/open").json()["session_id"]
    res = client.post("/memory/correct", json={
        "content": "My name is Ada",
        "session_id": sid,
    })
    assert res.status_code == 200
    data = res.json()
    assert "memory_id" in data
    assert len(data["memory_id"]) == 36


def test_memory_correct_with_supersedes(client):
    sid = client.post("/session/open").json()["session_id"]
    first = client.post("/memory/correct", json={
        "content": "I work in London",
        "session_id": sid,
    }).json()["memory_id"]

    res = client.post("/memory/correct", json={
        "content": "I work in Edinburgh",
        "session_id": sid,
        "supersedes": first,
    })
    assert res.status_code == 200
    assert "memory_id" in res.json()


# ---------------------------------------------------------------------------
# GET /audit
# ---------------------------------------------------------------------------

def test_audit_returns_events_list(client):
    res = client.get("/audit")
    assert res.status_code == 200
    data = res.json()
    assert "events" in data
    assert isinstance(data["events"], list)


def test_audit_limit_param(client):
    res = client.get("/audit?limit=5")
    assert res.status_code == 200
    assert len(res.json()["events"]) <= 5


def test_audit_records_correction(client):
    sid = client.post("/session/open").json()["session_id"]
    client.post("/memory/correct", json={
        "content": "I enjoy hiking on weekends",
        "session_id": sid,
    })
    events = client.get("/audit?limit=50").json()["events"]
    types = [e["event_type"] for e in events]
    assert "memory.correction" in types

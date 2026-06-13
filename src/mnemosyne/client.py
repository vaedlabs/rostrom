from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams

MEMORY_PATH = os.path.expanduser("~/.rostrom/memory/")
AUDIT_DB_PATH = os.path.expanduser("~/.rostrom/audit.db")
EMERGENCY_PATH = os.path.expanduser("~/.rostrom/emergency/")

_qdrant_client: QdrantClient | None = None


def _get_client() -> QdrantClient:
    global _qdrant_client
    if _qdrant_client is None:
        os.makedirs(MEMORY_PATH, exist_ok=True)
        _qdrant_client = QdrantClient(path=MEMORY_PATH)
    return _qdrant_client


def _ensure_collection(name: str) -> None:
    client = _get_client()
    existing = {c.name for c in client.get_collections().collections}
    if name not in existing:
        client.create_collection(
            collection_name=name,
            vectors_config=VectorParams(size=768, distance=Distance.COSINE),
        )


def get_memory_collection() -> str:
    _ensure_collection("rostrom_memory")
    return "rostrom_memory"


def get_audit_collection() -> str:
    _ensure_collection("rostrom_audit")
    return "rostrom_audit"


def get_audit_db() -> sqlite3.Connection:
    conn = sqlite3.connect(AUDIT_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def write_emergency(content: str, session_id: str) -> str:
    """Write content to the emergency folder when Qdrant is unavailable. Returns file path."""
    os.makedirs(EMERGENCY_PATH, exist_ok=True)
    filename = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}_{session_id[:8]}.txt"
    path = os.path.join(EMERGENCY_PATH, filename)
    with open(path, "w") as f:
        f.write(content)
    return path


def log_audit_event(
    event_type: str,
    session_id: str,
    actor: str,
    description: str,
    payload: dict | None = None,
) -> None:
    conn = get_audit_db()
    conn.execute(
        "INSERT INTO audit_events VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            str(uuid.uuid4()),
            event_type,
            datetime.now(timezone.utc).isoformat(),
            session_id,
            actor,
            description,
            json.dumps(payload) if payload else None,
        ),
    )
    conn.commit()
    conn.close()


def init_storage() -> None:
    os.makedirs(MEMORY_PATH, exist_ok=True)
    os.makedirs(EMERGENCY_PATH, exist_ok=True)
    get_memory_collection()
    get_audit_collection()
    conn = get_audit_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit_events (
            event_id    TEXT PRIMARY KEY,
            event_type  TEXT NOT NULL,
            timestamp   TEXT NOT NULL,
            session_id  TEXT,
            actor       TEXT NOT NULL,
            description TEXT NOT NULL,
            payload     TEXT
        )
    """)
    conn.commit()
    conn.close()

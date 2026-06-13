import uuid

from qdrant_client.models import Distance

from src.mnemosyne.client import _get_client, get_audit_db, init_storage


def test_storage_directory_auto_created(storage_paths):  # S-03
    assert not (storage_paths / "memory").exists()
    init_storage()
    assert (storage_paths / "memory").exists()


def test_cosine_distance_metric(storage_paths):  # S-04
    init_storage()
    collection = _get_client().get_collection("rostrom_memory")
    assert collection.config.params.vectors.distance == Distance.COSINE


def test_audit_event_persists(storage_paths):  # S-02
    init_storage()
    event_id = str(uuid.uuid4())

    conn = get_audit_db()
    conn.execute(
        "INSERT INTO audit_events VALUES (?, ?, ?, ?, ?, ?, ?)",
        (event_id, "session.open", "2026-01-01T00:00:00Z", "s-1", "janus", "User opened a session", None),
    )
    conn.commit()
    conn.close()

    conn2 = get_audit_db()
    row = conn2.execute(
        "SELECT * FROM audit_events WHERE event_id = ?", (event_id,)
    ).fetchone()
    conn2.close()

    assert row is not None
    assert row["event_type"] == "session.open"

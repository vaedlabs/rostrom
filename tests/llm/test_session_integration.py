import pytest

from src.mnemosyne.client import _get_client, get_memory_collection, init_storage
from src.mnemosyne.memory import write_memory
from src.mnemosyne.session import open_session, close_session


@pytest.mark.integration
async def test_above_threshold_compresses_and_archives(storage_paths):
    """Write enough content to cross 1,000 tokens; close session → episodic written, originals archived."""
    init_storage()
    sid = open_session()

    paragraph = (
        "The user is building Rostrom, a local AI assistant with persistent cross-session memory. "
        "The system uses three components: Mnemosyne for memory storage, Mimir for reasoning, "
        "and Janus as the web interface. Memory is stored in Qdrant with cosine similarity search "
        "and a decay formula that weights recent and frequently accessed memories higher. "
        "The user is particularly focused on getting the memory retrieval quality right before "
        "moving on to the reasoning layer. "
    )
    ids = []
    for i in range(12):
        mid = await write_memory(
            content=f"Memory {i + 1}: {paragraph}",
            memory_type="explicit",
            session_id=sid,
            source="user_input",
            confidence=0.9,
            tier="working",
        )
        ids.append(mid)

    episodic_id = await close_session(sid)

    assert episodic_id is not None, "Expected a compressed episodic memory to be written"

    client = _get_client()
    collection = get_memory_collection()

    episodic = client.retrieve(collection_name=collection, ids=[episodic_id], with_payload=True)
    assert episodic[0].payload["tier"] == "episodic"
    assert len(episodic[0].payload["content"]) > 0

    for mid in ids:
        result = client.retrieve(collection_name=collection, ids=[mid], with_payload=True)
        assert result[0].payload["tier"] == "archived"

import pytest

from src.mnemosyne.client import _get_client, get_memory_collection
from src.mnemosyne.memory import write_memory


@pytest.mark.integration
async def test_write_with_real_embed(storage_paths):
    memory_id = await write_memory(
        content="The user is building a local AI called Rostrom",
        memory_type="explicit",
        session_id="integration-session",
        source="user_input",
        confidence=0.9,
    )

    results = _get_client().retrieve(
        collection_name=get_memory_collection(),
        ids=[memory_id],
        with_payload=True,
        with_vectors=True,
    )
    assert len(results) == 1
    assert results[0].payload["memory_id"] == memory_id
    assert len(results[0].vector) == 768

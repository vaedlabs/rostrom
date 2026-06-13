import pytest

from src.mnemosyne.memory import write_memory, retrieve_memories


@pytest.mark.integration
async def test_semantic_top_result(storage_paths):
    """Write three distinct episodic memories; query related to one — correct memory ranks first."""
    target_id = await write_memory(
        content="The user is building a local AI assistant called Rostrom with persistent memory",
        memory_type="explicit",
        session_id="session-a",
        source="user_input",
        confidence=0.9,
        tier="episodic",
    )
    await write_memory(
        content="The user's favourite food is pizza and they enjoy Italian cuisine",
        memory_type="explicit",
        session_id="session-a",
        source="user_input",
        confidence=0.9,
        tier="episodic",
    )
    await write_memory(
        content="The user goes running three times a week and prefers morning sessions",
        memory_type="explicit",
        session_id="session-a",
        source="user_input",
        confidence=0.9,
        tier="episodic",
    )

    results = await retrieve_memories("What is the user building?", memory_tiers=["episodic"])

    assert results, "Expected at least one result"
    assert results[0]["memory_id"] == target_id

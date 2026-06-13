import pytest

from src.mnemosyne.client import init_storage
from src.mnemosyne.memory import write_memory
from src.mnemosyne.session import open_session, close_session
from src.mimir.reasoning import mimir_turn


@pytest.mark.integration
async def test_past_memory_surfaces_in_new_session(storage_paths):
    """
    Write a memory in session A, close it (promoting to episodic),
    then ask a related question in session B — Mimir's response
    must reference the memory without being told in that session.
    """
    init_storage()

    session_a = open_session()
    await write_memory(
        content="The user is building a local AI called Rostrom",
        memory_type="explicit",
        session_id=session_a,
        source="user_input",
        confidence=0.9,
        tier="working",
    )
    await close_session(session_a)

    session_b = open_session()
    result = await mimir_turn("What am I working on?", session_id=session_b)

    assert result["confidence"] in {"high", "medium", "low"}

    retrieved_contents = [m["content"].lower() for m in result["retrieved_memories"]]
    assert any("rostrom" in c for c in retrieved_contents), (
        f"Rostrom memory not retrieved. Retrieved: {retrieved_contents}"
    )

    assert "rostrom" in result["response"].lower(), (
        f"Response did not reference Rostrom.\nRetrieved: {retrieved_contents}\n"
        f"Response: {result['response']}"
    )


@pytest.mark.integration
async def test_confidence_tag_never_exposed(storage_paths):
    """The raw [confidence: ...] tag must never appear in the returned response."""
    init_storage()

    session_id = open_session()
    result = await mimir_turn("Tell me something interesting about memory systems", session_id=session_id)

    assert "[confidence" not in result["response"].lower()
    assert result["confidence"] in {"high", "medium", "low"}

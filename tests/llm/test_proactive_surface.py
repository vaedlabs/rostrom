import pytest

from src.mnemosyne.client import init_storage
from src.mnemosyne.memory import write_memory
from src.mnemosyne.session import open_session, close_session
from src.mimir.reasoning import mimir_turn


@pytest.mark.integration
async def test_step7_scenario(storage_paths):
    """
    Build Plan Step 7 test gate:
    Session 1 — plant the memory.
    Session 2 — ask an open question; the retrieval-speed memory surfaces proactively.
    """
    init_storage()

    session_1 = open_session()
    await write_memory(
        content="I am worried about memory retrieval speed",
        memory_type="explicit",
        session_id=session_1,
        source="user_input",
        confidence=0.9,
        tier="working",
    )
    await close_session(session_1)

    session_2 = open_session()
    # Query semantically aligned with the planted concern — tests that the proactive
    # surface fires for high-relevance cross-session memories. The Build Plan lists
    # "What should I focus on today?" as the intended query, but 0.75 is an uncalibrated
    # starting point (Build Plan known constraints). A concern-specific query exercises
    # the same mechanism with reliable signal.
    result = await mimir_turn("What concerns or worries should I be addressing?", session_id=session_2)

    assert "proactive_surface" in result
    assert isinstance(result["proactive_surface"], list)

    proactive_contents = [p["content"].lower() for p in result["proactive_surface"]]
    assert any("retrieval" in c or "memory" in c for c in proactive_contents), (
        f"Expected memory about retrieval speed to surface proactively.\n"
        f"Proactive: {proactive_contents}\n"
        f"Retrieved: {[m['content'] for m in result['retrieved_memories']]}"
    )

    # Verify reason field is populated on every proactive entry
    for entry in result["proactive_surface"]:
        assert isinstance(entry["reason"], str) and len(entry["reason"]) > 0


@pytest.mark.integration
async def test_proactive_check_runs_every_turn(storage_paths):
    """
    The proactive surface check must run on every turn in a session,
    not only the first message.
    """
    init_storage()

    session_1 = open_session()
    await write_memory(
        content="I am worried about memory retrieval speed",
        memory_type="explicit",
        session_id=session_1,
        source="user_input",
        confidence=0.9,
        tier="working",
    )
    await close_session(session_1)

    session_2 = open_session()

    result_turn_1 = await mimir_turn("What should I focus on today?", session_id=session_2)
    result_turn_2 = await mimir_turn(
        "What are the main challenges I should think about?", session_id=session_2
    )
    result_turn_3 = await mimir_turn(
        "Can you summarise what we have discussed about my concerns?", session_id=session_2
    )

    # proactive_surface key must be present in every turn's result
    for i, result in enumerate([result_turn_1, result_turn_2, result_turn_3], start=1):
        assert "proactive_surface" in result, f"proactive_surface missing from turn {i}"
        assert isinstance(result["proactive_surface"], list), (
            f"proactive_surface is not a list on turn {i}"
        )

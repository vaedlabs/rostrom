from datetime import datetime, timezone

from src.mimir.reasoning import _proactive_surface_check

_NOW = datetime.now(timezone.utc).isoformat()

CURRENT_SESSION = "session-current"
OTHER_SESSION = "session-other"


def _memory(relevance_score: float, session_id: str, **overrides) -> dict:
    m = {
        "content": "test memory content",
        "memory_id": "mem-001",
        "session_id": session_id,
        "created_at": _NOW,
        "category": "observation",
        "relevance_score": relevance_score,
    }
    m.update(overrides)
    return m


# ---------------------------------------------------------------------------
# Threshold and session checks
# ---------------------------------------------------------------------------

def test_includes_cross_session_above_threshold():
    memories = [_memory(0.80, OTHER_SESSION)]
    result = _proactive_surface_check(memories, CURRENT_SESSION)
    assert len(result) == 1
    assert result[0]["memory_id"] == "mem-001"


def test_excludes_current_session_even_above_threshold():
    memories = [_memory(0.90, CURRENT_SESSION)]
    result = _proactive_surface_check(memories, CURRENT_SESSION)
    assert result == []


def test_excludes_at_threshold_cross_session():
    memories = [_memory(0.60, OTHER_SESSION)]  # exactly at threshold — not above
    result = _proactive_surface_check(memories, CURRENT_SESSION)
    assert result == []


def test_excludes_well_below_threshold():
    memories = [_memory(0.40, OTHER_SESSION)]
    result = _proactive_surface_check(memories, CURRENT_SESSION)
    assert result == []


def test_boundary_just_above_threshold():
    memories = [_memory(0.601, OTHER_SESSION)]
    result = _proactive_surface_check(memories, CURRENT_SESSION)
    assert len(result) == 1


def test_empty_retrieved_returns_empty():
    result = _proactive_surface_check([], CURRENT_SESSION)
    assert result == []


def test_mixed_memories_only_qualifying_returned():
    memories = [
        _memory(0.90, OTHER_SESSION, memory_id="should-include"),
        _memory(0.90, CURRENT_SESSION, memory_id="same-session-exclude"),
        _memory(0.60, OTHER_SESSION, memory_id="below-threshold-exclude"),
        _memory(0.80, OTHER_SESSION, memory_id="also-include"),
    ]
    result = _proactive_surface_check(memories, CURRENT_SESSION)
    ids = {r["memory_id"] for r in result}
    assert ids == {"should-include", "also-include"}


# ---------------------------------------------------------------------------
# Output shape
# ---------------------------------------------------------------------------

def test_all_required_fields_present():
    memories = [_memory(0.85, OTHER_SESSION)]
    result = _proactive_surface_check(memories, CURRENT_SESSION)
    assert len(result) == 1
    entry = result[0]
    assert "content" in entry
    assert "memory_id" in entry
    assert "session_id" in entry
    assert "created_at" in entry
    assert "reason" in entry


def test_reason_field_is_non_empty_string():
    memories = [_memory(0.85, OTHER_SESSION)]
    result = _proactive_surface_check(memories, CURRENT_SESSION)
    assert isinstance(result[0]["reason"], str)
    assert len(result[0]["reason"]) > 0


def test_reason_includes_category():
    memories = [_memory(0.85, OTHER_SESSION, category="preference")]
    result = _proactive_surface_check(memories, CURRENT_SESSION)
    assert "preference" in result[0]["reason"]


def test_reason_includes_relevance_score():
    memories = [_memory(0.85, OTHER_SESSION)]
    result = _proactive_surface_check(memories, CURRENT_SESSION)
    assert "0.85" in result[0]["reason"]


def test_reason_includes_date():
    memories = [_memory(0.85, OTHER_SESSION, created_at="2026-05-31T10:00:00+00:00")]
    result = _proactive_surface_check(memories, CURRENT_SESSION)
    assert "2026-05-31" in result[0]["reason"]

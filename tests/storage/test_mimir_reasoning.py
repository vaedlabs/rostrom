import pytest

from src.mimir.reasoning import retrieval_gate, strip_confidence


# ---------------------------------------------------------------------------
# strip_confidence
# ---------------------------------------------------------------------------

def test_confidence_tag_stripped_high():
    raw = "Here is my response.\n[confidence: high]"
    text, confidence = strip_confidence(raw)
    assert confidence == "high"
    assert "[confidence" not in text
    assert text == "Here is my response."


def test_confidence_tag_stripped_medium():
    raw = "Some answer here.\n[confidence: medium]"
    text, confidence = strip_confidence(raw)
    assert confidence == "medium"
    assert text == "Some answer here."


def test_confidence_tag_stripped_low():
    raw = "I am not sure.\n[confidence: low]"
    text, confidence = strip_confidence(raw)
    assert confidence == "low"
    assert text == "I am not sure."


def test_confidence_tag_case_insensitive():
    raw = "Answer.\n[Confidence: High]"
    text, confidence = strip_confidence(raw)
    assert confidence == "high"
    assert "[" not in text


def test_confidence_fallback_when_tag_missing():
    raw = "A response with no confidence tag at all."
    text, confidence = strip_confidence(raw)
    assert confidence == "medium"
    assert text == raw.rstrip()


def test_confidence_tag_with_trailing_whitespace():
    raw = "Response text.\n[confidence: low]\n\n"
    text, confidence = strip_confidence(raw)
    assert confidence == "low"
    assert text == "Response text."


# ---------------------------------------------------------------------------
# retrieval_gate
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("phrase", [
    "ok", "okay", "thanks", "thank you", "sure", "got it",
    "yes", "no", "tell me more", "go on", "continue",
    "great", "cool", "interesting", "alright", "sounds good",
    "understood", "i see", "makes sense", "right", "yep",
])
def test_retrieval_gate_skips_trivial(phrase):
    assert retrieval_gate(phrase) is False


@pytest.mark.parametrize("question", [
    "What am I working on?",
    "Can you remind me what we discussed about Rostrom?",
    "What should I focus on this week?",
    "Tell me about the memory retrieval system",
])
def test_retrieval_gate_passes_substantive(question):
    assert retrieval_gate(question) is True


def test_retrieval_gate_skips_short_non_trivial():
    # Three words — not in trivial set but too short
    assert retrieval_gate("how are you") is False


def test_retrieval_gate_passes_four_words():
    assert retrieval_gate("what is Rostrom doing") is True

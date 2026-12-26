from agent_runtime.context.input_arbitration import arbitrate_inputs
from agent_runtime.context.turn_plan import TurnMode

def test_chat_turn_text_is_primary():
    result = arbitrate_inputs(turn_mode=TurnMode.CHAT, has_text=True, has_speech=False, has_screen=False, text_timestamp=100, speech_timestamp=None)
    assert result["primary_intent_source"] == "text"
    assert result["primary_evidence_sources"] == ["text"]
    assert result["conflicts"] == []

def test_chat_turn_speech_overrides_older_text():
    result = arbitrate_inputs(turn_mode=TurnMode.CHAT, has_text=True, has_speech=True, has_screen=False, text_timestamp=100, speech_timestamp=200)
    assert result["primary_intent_source"] == "speech"
    assert "text" in result["secondary_supporting_sources"]

def test_chat_turn_text_overrides_older_speech():
    result = arbitrate_inputs(turn_mode=TurnMode.CHAT, has_text=True, has_speech=True, has_screen=False, text_timestamp=200, speech_timestamp=100)
    assert result["primary_intent_source"] == "text"
    assert "speech" in result["secondary_supporting_sources"]

def test_screen_grounded_turn_screen_is_primary_evidence():
    result = arbitrate_inputs(turn_mode=TurnMode.SCREEN_GROUNDED, has_text=True, has_speech=False, has_screen=True, text_timestamp=100, speech_timestamp=None)
    assert result["primary_intent_source"] == "text"
    assert "screen" in result["primary_evidence_sources"]

def test_screen_followup_screen_is_evidence_with_deictic_intent():
    result = arbitrate_inputs(turn_mode=TurnMode.SCREEN_FOLLOWUP, has_text=True, has_speech=False, has_screen=True, text_timestamp=100, speech_timestamp=None)
    assert result["primary_intent_source"] == "text"
    assert "screen" in result["primary_evidence_sources"]

def test_screen_grounded_with_text_and_speech_and_screen():
    result = arbitrate_inputs(turn_mode=TurnMode.SCREEN_GROUNDED, has_text=True, has_speech=True, has_screen=True, text_timestamp=100, speech_timestamp=200)
    assert result["primary_intent_source"] == "speech"
    assert "screen" in result["primary_evidence_sources"]
    assert "text" in result["secondary_supporting_sources"]
    assert len(result["conflicts"]) > 0

def test_no_inputs_returns_empty():
    result = arbitrate_inputs(turn_mode=TurnMode.CHAT, has_text=False, has_speech=False, has_screen=False, text_timestamp=None, speech_timestamp=None)
    assert result["primary_intent_source"] is None
    assert result["primary_evidence_sources"] == []

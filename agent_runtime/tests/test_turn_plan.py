import json
from agent_runtime.context.turn_plan import TurnPlan, TurnMode

def test_parses_valid_organizer_json():
    raw = {
        "turn_mode": "screen_grounded_turn",
        "primary_user_intent": "User wants help with code on screen.",
        "secondary_intent": None,
        "continue_visual_focus": True,
        "needs_fresh_capture": True,
        "can_answer_with_existing_visual": False,
        "reply_context_summary": "First screen-grounded turn.",
        "memory_write_summary": "User asked about code.",
        "reasoning_confidence": 0.85,
        "organizer_reason": "Explicit screen reference in utterance.",
    }
    plan = TurnPlan.from_organizer_output(raw)
    assert plan.turn_mode == TurnMode.SCREEN_GROUNDED
    assert plan.needs_fresh_capture is True
    assert plan.reasoning_confidence == 0.85

def test_defaults_to_chat_turn_on_invalid_json():
    plan = TurnPlan.from_organizer_output({"garbage": True})
    assert plan.turn_mode == TurnMode.CHAT
    assert plan.needs_fresh_capture is False
    assert plan.reasoning_confidence == 0.0
    assert "fallback" in plan.organizer_reason.lower()

def test_parses_json_string():
    raw_str = json.dumps({
        "turn_mode": "screen_followup_turn",
        "primary_user_intent": "Follow-up question about screen.",
        "continue_visual_focus": True,
        "needs_fresh_capture": True,
        "can_answer_with_existing_visual": False,
        "reply_context_summary": "Continuing screen discussion.",
        "memory_write_summary": "",
        "reasoning_confidence": 0.78,
        "organizer_reason": "Short deictic follow-up.",
    })
    plan = TurnPlan.from_json_string(raw_str)
    assert plan.turn_mode == TurnMode.SCREEN_FOLLOWUP

def test_to_dict_serializes_turn_mode_as_string():
    plan = TurnPlan.from_organizer_output({
        "turn_mode": "screen_grounded_turn",
        "primary_user_intent": "Help with screen.",
        "continue_visual_focus": True,
        "needs_fresh_capture": True,
        "can_answer_with_existing_visual": False,
        "reply_context_summary": "",
        "memory_write_summary": "",
        "reasoning_confidence": 0.9,
        "organizer_reason": "Explicit screen reference.",
    })
    d = plan.to_dict()
    assert d["turn_mode"] == "screen_grounded_turn"
    assert isinstance(d["turn_mode"], str)

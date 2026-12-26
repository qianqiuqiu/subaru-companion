import json
from agent_runtime.context.envelope import InputEnvelope
from agent_runtime.context.turn_organizer import TurnOrganizer
from agent_runtime.context.turn_plan import TurnMode, TurnPlan
from agent_runtime.context.visual_focus import VisualFocusState

class FakeTurnClassifier:
    def __init__(self, response: str = "") -> None:
        self.response = response
        self.calls: list[str] = []

    def classify_turn(self, *, prompt: str) -> str:
        self.calls.append(prompt)
        return self.response

def test_organizer_produces_screen_grounded_plan():
    classifier = FakeTurnClassifier(
        response=json.dumps({
            "turn_mode": "screen_grounded_turn",
            "primary_user_intent": "User wants to discuss screen content.",
            "secondary_intent": None,
            "continue_visual_focus": True,
            "needs_fresh_capture": True,
            "can_answer_with_existing_visual": False,
            "reply_context_summary": "New screen-grounded turn.",
            "memory_write_summary": "",
            "reasoning_confidence": 0.9,
            "organizer_reason": "Explicit screen reference.",
        })
    )
    organizer = TurnOrganizer(classifier=classifier)
    envelope = InputEnvelope.from_events([{"type": "user_text", "text": "你看看这个界面", "timestamp": 100}])
    plan = organizer.organize(envelope=envelope, visual_focus=VisualFocusState(), conversation_bridge="", visual_bridge="")
    assert plan.turn_mode == TurnMode.SCREEN_GROUNDED
    assert plan.needs_fresh_capture is True
    assert len(classifier.calls) == 1

def test_organizer_falls_back_on_empty_response():
    classifier = FakeTurnClassifier(response="")
    organizer = TurnOrganizer(classifier=classifier)
    envelope = InputEnvelope.from_events([{"type": "user_text", "text": "聊聊天", "timestamp": 100}])
    plan = organizer.organize(envelope=envelope, visual_focus=VisualFocusState(), conversation_bridge="", visual_bridge="")
    assert plan.turn_mode == TurnMode.CHAT
    assert "fallback" in plan.organizer_reason.lower()

def test_organizer_falls_back_on_invalid_json():
    classifier = FakeTurnClassifier(response="not json")
    organizer = TurnOrganizer(classifier=classifier)
    envelope = InputEnvelope.from_events([{"type": "user_text", "text": "随便聊聊", "timestamp": 100}])
    plan = organizer.organize(envelope=envelope, visual_focus=VisualFocusState(), conversation_bridge="", visual_bridge="")
    assert plan.turn_mode == TurnMode.CHAT

def test_organizer_falls_back_on_classifier_exception():
    class FailingClassifier:
        def classify_turn(self, *, prompt: str) -> str:
            raise RuntimeError("API error")
    organizer = TurnOrganizer(classifier=FailingClassifier())
    envelope = InputEnvelope.from_events([{"type": "user_text", "text": "hello", "timestamp": 100}])
    plan = organizer.organize(envelope=envelope, visual_focus=VisualFocusState(), conversation_bridge="", visual_bridge="")
    assert plan.turn_mode == TurnMode.CHAT
    assert "fallback" in plan.organizer_reason.lower()

def test_organizer_prompt_includes_visual_bridge():
    classifier = FakeTurnClassifier(
        response=json.dumps({
            "turn_mode": "screen_followup_turn",
            "primary_user_intent": "Follow-up.",
            "continue_visual_focus": True,
            "needs_fresh_capture": True,
            "can_answer_with_existing_visual": False,
            "reply_context_summary": "",
            "memory_write_summary": "",
            "reasoning_confidence": 0.8,
            "organizer_reason": "Deictic follow-up.",
        })
    )
    organizer = TurnOrganizer(classifier=classifier)
    envelope = InputEnvelope.from_events([{"type": "user_text", "text": "那这个呢", "timestamp": 200}])
    focus = VisualFocusState(visual_focus_active=True, last_visual_turn_id="turn-1", last_visual_summary="VS Code error page", last_turn_mode=TurnMode.SCREEN_GROUNDED)
    plan = organizer.organize(envelope=envelope, visual_focus=focus, conversation_bridge="用户：你看看这个 → 回复：有个错误", visual_bridge="上一轮视觉上下文：VS Code error page")
    assert "VS Code error page" in classifier.calls[0]
    assert plan.turn_mode == TurnMode.SCREEN_FOLLOWUP

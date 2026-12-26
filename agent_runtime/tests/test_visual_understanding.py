import json
from agent_runtime.context.visual_understanding import VisualUnderstanding
from agent_runtime.context.turn_plan import TurnMode

class FakeScreenAnalyzer:
    def __init__(self, response: str = "") -> None:
        self.response = response
        self.calls: list[dict] = []
    def analyze_screen(self, *, prompt: str, image_base64: str, mime_type: str) -> str:
        self.calls.append({"prompt": prompt, "image_base64": image_base64})
        return self.response

def test_focused_analysis_returns_structured_output():
    analyzer = FakeScreenAnalyzer(response=json.dumps({
        "screen_type": "code_editor", "ui_regions": ["editor", "terminal"],
        "detected_focus": "Error on line 42", "important_texts": ["TypeError: undefined is not a function"],
        "likely_user_goal": "Fix the error", "change_summary": "", "uncertainties": [],
    }))
    vu = VisualUnderstanding(analyzer=analyzer)
    result = vu.analyze(turn_mode=TurnMode.SCREEN_GROUNDED, user_intent="Help me fix this error",
                        image_base64="img", mime_type="image/png", previous_visual_summary=None)
    assert result["screen_type"] == "code_editor"
    assert len(analyzer.calls) == 1

def test_ambient_analysis_for_chat_turn():
    analyzer = FakeScreenAnalyzer(response=json.dumps({
        "screen_type": "browser", "ui_regions": [], "detected_focus": "News article",
        "important_texts": [], "likely_user_goal": "", "change_summary": "", "uncertainties": [],
    }))
    vu = VisualUnderstanding(analyzer=analyzer)
    result = vu.analyze(turn_mode=TurnMode.CHAT, user_intent="Just chatting",
                        image_base64="img", mime_type="image/png", previous_visual_summary=None)
    assert result["screen_type"] == "browser"

def test_skips_analysis_when_no_image():
    analyzer = FakeScreenAnalyzer()
    vu = VisualUnderstanding(analyzer=analyzer)
    result = vu.analyze(turn_mode=TurnMode.SCREEN_GROUNDED, user_intent="Help me",
                        image_base64=None, mime_type=None, previous_visual_summary=None)
    assert result is None
    assert len(analyzer.calls) == 0

def test_returns_none_on_empty_response():
    analyzer = FakeScreenAnalyzer(response="")
    vu = VisualUnderstanding(analyzer=analyzer)
    result = vu.analyze(turn_mode=TurnMode.SCREEN_GROUNDED, user_intent="Help me",
                        image_base64="img", mime_type="image/png", previous_visual_summary=None)
    assert result is None

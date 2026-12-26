from agent_runtime.context.bridges import build_conversation_bridge, build_visual_bridge
from agent_runtime.context.visual_focus import VisualFocusState
from agent_runtime.context.turn_plan import TurnMode

def test_conversation_bridge_from_recent_turns():
    recent_turns = [
        {"user_text": "晚上好", "reply_text": "晚上好，今天辛苦了。", "affect_tag": "warm"},
        {"user_text": "你看看这段代码", "reply_text": "这里有个 off-by-one 错误。", "affect_tag": "focused"},
    ]
    bridge = build_conversation_bridge(recent_turns)
    assert "代码" in bridge or "off-by-one" in bridge
    assert len(bridge) <= 400

def test_conversation_bridge_empty_turns():
    bridge = build_conversation_bridge([])
    assert bridge == ""

def test_visual_bridge_when_focus_active():
    focus = VisualFocusState(
        visual_focus_active=True, last_visual_turn_id="turn-2",
        last_visual_summary="VS Code showing TypeError on line 42",
        last_turn_mode=TurnMode.SCREEN_GROUNDED,
    )
    bridge = build_visual_bridge(focus)
    assert "VS Code" in bridge
    assert "TypeError" in bridge

def test_visual_bridge_when_focus_inactive():
    focus = VisualFocusState()
    bridge = build_visual_bridge(focus)
    assert bridge == ""

from agent_runtime.context.visual_focus import VisualFocusState
from agent_runtime.context.turn_plan import TurnMode

def test_initial_state_is_inactive():
    state = VisualFocusState()
    assert state.visual_focus_active is False
    assert state.last_visual_turn_id is None

def test_enters_visual_focus_on_screen_grounded_turn():
    state = VisualFocusState()
    state = state.after_turn(turn_id="turn-1", turn_mode=TurnMode.SCREEN_GROUNDED, visual_summary="VS Code showing error on line 42")
    assert state.visual_focus_active is True
    assert state.last_visual_turn_id == "turn-1"
    assert state.last_visual_summary == "VS Code showing error on line 42"

def test_stays_in_visual_focus_on_followup():
    state = VisualFocusState()
    state = state.after_turn(turn_id="turn-1", turn_mode=TurnMode.SCREEN_GROUNDED, visual_summary="Error page")
    state = state.after_turn(turn_id="turn-2", turn_mode=TurnMode.SCREEN_FOLLOWUP, visual_summary="Same error page, scrolled down")
    assert state.visual_focus_active is True
    assert state.last_visual_turn_id == "turn-2"

def test_exits_visual_focus_on_chat_turn():
    state = VisualFocusState()
    state = state.after_turn(turn_id="turn-1", turn_mode=TurnMode.SCREEN_GROUNDED, visual_summary="Error page")
    state = state.after_turn(turn_id="turn-2", turn_mode=TurnMode.CHAT, visual_summary=None)
    assert state.visual_focus_active is False
    assert state.last_visual_summary == "Error page"

def test_visual_summary_decays_after_non_visual_turns():
    state = VisualFocusState()
    state = state.after_turn(turn_id="turn-1", turn_mode=TurnMode.SCREEN_GROUNDED, visual_summary="Apple on desk")
    # 1st chat turn: summary still kept (turns_since_visual=1 < VISUAL_DECAY_TURNS=2)
    state = state.after_turn(turn_id="turn-2", turn_mode=TurnMode.CHAT, visual_summary=None)
    assert state.last_visual_summary == "Apple on desk"
    assert state.turns_since_visual == 1
    # 2nd chat turn: summary cleared (turns_since_visual=2 >= VISUAL_DECAY_TURNS=2)
    state = state.after_turn(turn_id="turn-3", turn_mode=TurnMode.CHAT, visual_summary=None)
    assert state.last_visual_summary is None
    assert state.turns_since_visual == 2

def test_visual_summary_resets_on_new_visual_turn():
    state = VisualFocusState()
    state = state.after_turn(turn_id="turn-1", turn_mode=TurnMode.SCREEN_GROUNDED, visual_summary="Apple")
    state = state.after_turn(turn_id="turn-2", turn_mode=TurnMode.CHAT, visual_summary=None)
    state = state.after_turn(turn_id="turn-3", turn_mode=TurnMode.SCREEN_GROUNDED, visual_summary="New image")
    assert state.last_visual_summary == "New image"
    assert state.turns_since_visual == 0

def test_serializes_to_dict_and_back():
    state = VisualFocusState()
    state = state.after_turn(turn_id="turn-1", turn_mode=TurnMode.SCREEN_GROUNDED, visual_summary="Code editor")
    restored = VisualFocusState.from_dict(state.to_dict())
    assert restored.visual_focus_active is True
    assert restored.last_visual_turn_id == "turn-1"
    assert restored.turns_since_visual == 0

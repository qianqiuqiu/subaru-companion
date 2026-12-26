from __future__ import annotations
from agent_runtime.context.visual_focus import VisualFocusState

MAX_BRIDGE_LENGTH = 400


def build_conversation_bridge(recent_turns: list[dict], max_turns: int = 4) -> str:
    if not recent_turns:
        return ""
    selected = recent_turns[-max_turns:]
    lines: list[str] = []
    for turn in selected:
        user = turn.get("user_text", "")
        reply = turn.get("reply_text", "")
        lines.append(f"用户：{user} → 回复：{reply}")
    bridge = "\n".join(lines)
    if len(bridge) > MAX_BRIDGE_LENGTH:
        bridge = bridge[-MAX_BRIDGE_LENGTH:]
    return bridge


def build_visual_bridge(focus: VisualFocusState) -> str:
    if not focus.visual_focus_active:
        return ""
    if not focus.last_visual_summary:
        return ""
    return f"上一轮视觉上下文：{focus.last_visual_summary}"

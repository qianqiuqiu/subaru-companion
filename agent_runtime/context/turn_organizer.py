from __future__ import annotations
import logging
from agent_runtime.context.envelope import InputEnvelope
from agent_runtime.context.turn_plan import TurnPlan
from agent_runtime.context.visual_focus import VisualFocusState

logger = logging.getLogger(__name__)

ORGANIZER_SYSTEM_PROMPT = """\
You are a turn organizer for a desktop companion app. Given the user's current input, recent conversation context, and visual focus state, classify this turn.

Return a JSON object with these fields:
- turn_mode: one of "chat_turn", "screen_grounded_turn", "screen_followup_turn"
- primary_user_intent: what the user is trying to do (1 sentence)
- secondary_intent: optional secondary intent or null
- continue_visual_focus: bool, whether to stay in visual focus
- needs_fresh_capture: bool, whether a new screenshot is needed
- can_answer_with_existing_visual: bool, whether the existing visual summary is enough
- reply_context_summary: 1-sentence context for the reply generator
- memory_write_summary: 1-sentence summary for memory persistence
- reasoning_confidence: float 0-1
- organizer_reason: 1-sentence reason for the classification

Return ONLY valid JSON, no markdown fences, no explanation."""


def _build_organizer_prompt(*, envelope: InputEnvelope, visual_focus: VisualFocusState, conversation_bridge: str, visual_bridge: str) -> str:
    user_input = envelope.latest_text or envelope.latest_speech or ""
    sections = [
        ORGANIZER_SYSTEM_PROMPT,
        f"\n用户输入：{user_input}",
        f"视觉焦点激活：{visual_focus.visual_focus_active}",
        f"有视觉上下文：{envelope.has_visual_context}",
    ]
    if conversation_bridge:
        sections.append(f"近期对话桥：\n{conversation_bridge}")
    if visual_bridge:
        sections.append(f"视觉桥：{visual_bridge}")
    if envelope.existing_visual_summary:
        sections.append(f"已有视觉摘要：{envelope.existing_visual_summary}")
    return "\n".join(sections)


class TurnOrganizer:
    def __init__(self, *, classifier) -> None:
        self._classifier = classifier

    def organize(self, *, envelope: InputEnvelope, visual_focus: VisualFocusState, conversation_bridge: str, visual_bridge: str) -> TurnPlan:
        prompt = _build_organizer_prompt(envelope=envelope, visual_focus=visual_focus, conversation_bridge=conversation_bridge, visual_bridge=visual_bridge)
        try:
            raw_response = self._classifier.classify_turn(prompt=prompt)
        except Exception:
            logger.warning("TurnOrganizer classification failed, using fallback", exc_info=True)
            return TurnPlan._fallback()
        if not raw_response:
            return TurnPlan._fallback()
        return TurnPlan.from_json_string(raw_response)

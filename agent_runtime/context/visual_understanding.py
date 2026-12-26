from __future__ import annotations
import json
import logging
from agent_runtime.context.turn_plan import TurnMode

logger = logging.getLogger(__name__)

FOCUSED_PROMPT = """\
Analyze this screenshot in detail. The user's intent: {intent}
{previous_context}
Return a JSON object with:
- screen_type: what kind of screen (code_editor, browser, document, chat, settings, error, other)
- ui_regions: list of notable UI regions visible (e.g. ["sidebar", "editor", "terminal", "error_panel"])
- detected_focus: what part of the screen the user is likely focused on
- important_texts: list of key text strings visible and relevant
- likely_user_goal: what the user probably wants help with
- change_summary: what changed compared to previous visual context (if any)
- uncertainties: list of things you're unsure about
Return ONLY valid JSON."""

AMBIENT_PROMPT = """\
Briefly describe what's on this screen for context awareness.
Return a JSON object with:
- screen_type: what kind of screen
- ui_regions: []
- detected_focus: main visible content
- important_texts: []
- likely_user_goal: ""
- change_summary: ""
- uncertainties: []
Return ONLY valid JSON."""

class VisualUnderstanding:
    def __init__(self, *, analyzer) -> None:
        self._analyzer = analyzer

    def analyze(self, *, turn_mode: TurnMode, user_intent: str, image_base64: str | None,
                mime_type: str | None, previous_visual_summary: str | None) -> dict | None:
        if not image_base64 or not mime_type:
            return None
        if turn_mode in (TurnMode.SCREEN_GROUNDED, TurnMode.SCREEN_FOLLOWUP):
            previous_context = f"Previous visual context: {previous_visual_summary}" if previous_visual_summary else ""
            prompt = FOCUSED_PROMPT.format(intent=user_intent, previous_context=previous_context)
        else:
            prompt = AMBIENT_PROMPT
        try:
            raw = self._analyzer.analyze_screen(prompt=prompt, image_base64=image_base64, mime_type=mime_type)
        except Exception:
            logger.warning("VisualUnderstanding analysis failed", exc_info=True)
            return None
        if not raw:
            return None
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return None

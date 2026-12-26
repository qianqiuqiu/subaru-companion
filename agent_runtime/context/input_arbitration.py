from __future__ import annotations
from agent_runtime.context.turn_plan import TurnMode


def arbitrate_inputs(
    *,
    turn_mode: TurnMode,
    has_text: bool,
    has_speech: bool,
    has_screen: bool,
    text_timestamp: int | None,
    speech_timestamp: int | None,
) -> dict:
    primary_intent_source: str | None = None
    primary_evidence_sources: list[str] = []
    secondary_supporting_sources: list[str] = []
    conflicts: list[str] = []
    resolution_note = ""

    if has_text and has_speech:
        text_ts = text_timestamp or 0
        speech_ts = speech_timestamp or 0
        if speech_ts >= text_ts:
            primary_intent_source = "speech"
            secondary_supporting_sources.append("text")
            conflicts.append("text_and_speech_both_present")
            resolution_note = "Speech is newer, used as primary intent; text kept as supporting."
        else:
            primary_intent_source = "text"
            secondary_supporting_sources.append("speech")
            conflicts.append("text_and_speech_both_present")
            resolution_note = "Text is newer, used as primary intent; speech kept as supporting."
    elif has_text:
        primary_intent_source = "text"
    elif has_speech:
        primary_intent_source = "speech"

    if turn_mode in (TurnMode.SCREEN_GROUNDED, TurnMode.SCREEN_FOLLOWUP):
        if has_screen:
            primary_evidence_sources.append("screen")
        if primary_intent_source:
            primary_evidence_sources.append(primary_intent_source)
    else:
        if primary_intent_source:
            primary_evidence_sources.append(primary_intent_source)
        if has_screen:
            secondary_supporting_sources.append("screen")

    if not (has_text and has_speech):
        conflicts = []
        resolution_note = ""

    return {
        "primary_intent_source": primary_intent_source,
        "primary_evidence_sources": primary_evidence_sources,
        "secondary_supporting_sources": secondary_supporting_sources,
        "conflicts": conflicts,
        "resolution_note": resolution_note,
    }

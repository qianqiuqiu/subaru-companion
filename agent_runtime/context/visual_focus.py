from __future__ import annotations
from dataclasses import dataclass
from agent_runtime.context.turn_plan import TurnMode

# After this many consecutive non-visual turns, clear the visual summary
# so it stops influencing conversation.
VISUAL_DECAY_TURNS = 2

@dataclass(frozen=True)
class VisualFocusState:
    visual_focus_active: bool = False
    last_visual_turn_id: str | None = None
    last_visual_summary: str | None = None
    last_turn_mode: TurnMode | None = None
    turns_since_visual: int = 0

    def after_turn(self, *, turn_id: str, turn_mode: TurnMode, visual_summary: str | None) -> VisualFocusState:
        if turn_mode in (TurnMode.SCREEN_GROUNDED, TurnMode.SCREEN_FOLLOWUP):
            return VisualFocusState(
                visual_focus_active=True, last_visual_turn_id=turn_id,
                last_visual_summary=visual_summary or self.last_visual_summary,
                last_turn_mode=turn_mode,
                turns_since_visual=0,
            )
        new_count = self.turns_since_visual + 1
        keep_summary = self.last_visual_summary if new_count < VISUAL_DECAY_TURNS else None
        return VisualFocusState(
            visual_focus_active=False, last_visual_turn_id=self.last_visual_turn_id,
            last_visual_summary=keep_summary,
            last_turn_mode=turn_mode,
            turns_since_visual=new_count,
        )

    def to_dict(self) -> dict:
        return {
            "visual_focus_active": self.visual_focus_active,
            "last_visual_turn_id": self.last_visual_turn_id,
            "last_visual_summary": self.last_visual_summary,
            "last_turn_mode": self.last_turn_mode.value if self.last_turn_mode else None,
            "turns_since_visual": self.turns_since_visual,
        }

    @classmethod
    def from_dict(cls, data: dict) -> VisualFocusState:
        last_turn_mode = None
        if data.get("last_turn_mode"):
            try:
                last_turn_mode = TurnMode(data["last_turn_mode"])
            except ValueError:
                pass
        return cls(
            visual_focus_active=bool(data.get("visual_focus_active", False)),
            last_visual_turn_id=data.get("last_visual_turn_id"),
            last_visual_summary=data.get("last_visual_summary"),
            last_turn_mode=last_turn_mode,
            turns_since_visual=int(data.get("turns_since_visual", 0)),
        )

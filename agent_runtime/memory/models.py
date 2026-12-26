from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class Episode:
    id: str
    session_id: str
    started_at: datetime
    summary: str = ""
    is_active: bool = True
    turn_count: int = 0
    last_interaction_at: datetime | None = None
    last_affect_tag: str = "calm"
    closure_hint: str | None = None
    ended_at: datetime | None = None


@dataclass
class Fact:
    id: int | None = None
    session_id: str = ""
    fact_key: str = ""
    fact_value: str = ""
    confidence: float = 1.0
    source_episode_id: str | None = None
    mentioned_count: int = 1
    first_seen_at: datetime | None = None
    updated_at: datetime | None = None
    last_mentioned_at: datetime | None = None
    is_active: bool = True


@dataclass
class LongTermProfile:
    version: int = 1
    derived_at: datetime | None = None
    user_traits: dict[str, Any] = field(default_factory=dict)
    relationship: dict[str, Any] = field(default_factory=dict)
    important_events: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class MemoryContext:
    """Unused in production — kept for API compatibility."""

    persona_traits: dict[str, Any] = field(default_factory=dict)
    current_episode: list[dict[str, Any]] = field(default_factory=list)
    relevant_facts: list[Fact] = field(default_factory=list)
    referenced_past: list[dict[str, Any]] | None = None
    episode_summary: str = ""


@dataclass
class TraitPromotion:
    fact: Fact
    proposed_trait: str
    confidence: float


@dataclass
class VisualObservation:
    id: int | None = None
    session_id: str = ""
    episode_id: str = ""
    turn_id: str = ""
    observed_at: datetime | None = None
    screen_type: str = ""
    active_app: str = ""
    window_title: str = ""
    detected_focus: str = ""
    likely_user_goal: str = ""
    important_texts: list[str] = field(default_factory=list)
    summary_text: str = ""

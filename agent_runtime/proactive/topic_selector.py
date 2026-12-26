"""Multi-candidate topic selection for proactive interactions."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent_runtime.memory.models import Fact, VisualObservation
    from agent_runtime.memory.behavior_pattern import BehaviorPattern


@dataclass
class TopicCandidate:
    category: str       # "fact_followup" | "routine_care" | "activity_comment" | "mood_care" | "companionship"
    content_hint: str
    score: float
    source_key: str = ""


_SECONDS_PER_DAY = 86_400
_TIME_SENSITIVE_RE = re.compile(r"(考试|面试|截止|deadline|比赛|开会|交付|上线|发布|答辩)")
_SKIP_KEYS = {"preferredName", "mood"}

# Module-level history for diversity penalty
_recent_topics: dict[str, list[tuple[str, str, datetime]]] = {}
_MAX_HISTORY = 5


def record_proactive_topic(session_id: str, category: str, source_key: str) -> None:
    """Record a topic that was used, for diversity penalty."""
    history = _recent_topics.setdefault(session_id, [])
    history.append((category, source_key, datetime.now()))
    if len(history) > _MAX_HISTORY:
        history.pop(0)


class TopicSelector:
    def select(
        self,
        *,
        facts: list["Fact"],
        patterns: list["BehaviorPattern"],
        visual_obs: list["VisualObservation"],
        emotion_state: dict,
        current_hour: int,
        session_id: str = "",
        related_facts: dict[str, str] | None = None,
    ) -> TopicCandidate | None:
        """Score all candidate topics and return the best one, or None."""
        candidates: list[TopicCandidate] = []

        candidates.extend(self._generate_fact_followups(facts, related_facts or {}))
        candidates.extend(self._generate_routine_care(patterns, current_hour))
        candidates.extend(self._generate_activity_comments(visual_obs))
        candidates.extend(self._generate_mood_care(emotion_state, patterns))

        if not candidates:
            return None

        # Apply adjustments
        history = _recent_topics.get(session_id, [])
        now = datetime.now()

        for c in candidates:
            # Diversity penalty: same category as recent topic
            for cat, key, ts in history:
                if c.category == cat:
                    c.score *= 0.4
                    break

            # Dedup: same source_key used in last 4 hours
            for cat, key, ts in history:
                if c.source_key and c.source_key == key and (now - ts).total_seconds() < 4 * 3600:
                    c.score = 0
                    break

            # Time-of-day adaptation
            if current_hour >= 22 or current_hour < 6:
                if c.category in ("routine_care", "mood_care"):
                    c.score += 0.15
            else:
                if c.category == "activity_comment":
                    c.score += 0.1

        # Filter zero-score and pick best
        candidates = [c for c in candidates if c.score > 0]
        if not candidates:
            return None

        candidates.sort(key=lambda c: c.score, reverse=True)
        return candidates[0]

    def _generate_fact_followups(self, facts: list["Fact"], related_facts: dict[str, str]) -> list[TopicCandidate]:
        """Generate candidates from remembered facts worth following up on."""
        candidates = []
        now = datetime.now()

        for fact in facts:
            if fact.fact_key in _SKIP_KEYS:
                continue
            if fact.confidence < 0.4:
                continue

            days_since = 0.0
            if fact.last_mentioned_at:
                days_since = (now - fact.last_mentioned_at).total_seconds() / _SECONDS_PER_DAY
                if days_since < 2:
                    continue  # Too recent to bring up again

            base_score = fact.confidence * 0.5 + min(0.3, days_since / 14 * 0.3)

            if _TIME_SENSITIVE_RE.search(fact.fact_value):
                base_score += 0.3

            # If this fact has graph relations, build a combined topic (more interesting)
            related_value = related_facts.get(fact.fact_key)
            if related_value:
                hint = f"你之前提到{fact.fact_key}是{fact.fact_value}，而且还有{related_value}"
                base_score += 0.15  # Bonus for having a connection
            else:
                hint = f"你之前提到{fact.fact_key}是{fact.fact_value}"

            candidates.append(TopicCandidate(
                category="fact_followup",
                content_hint=hint,
                score=base_score,
                source_key=fact.fact_key,
            ))

        return candidates

    def _generate_routine_care(self, patterns: list["BehaviorPattern"], current_hour: int) -> list[TopicCandidate]:
        """Generate candidates based on the user's schedule and routine patterns."""
        candidates = []

        for p in patterns:
            if p.pattern_type != "schedule":
                continue
            meta = p.metadata
            schedule_type = meta.get("type", "")
            peak_hours = meta.get("peak_hours", [])

            # Night owl working late
            if schedule_type == "夜猫子" and current_hour >= 23:
                candidates.append(TopicCandidate(
                    category="routine_care",
                    content_hint="主人又这么晚了",
                    score=0.6,
                    source_key="schedule_late",
                ))

            # Outside peak hours (unusual silence)
            if peak_hours and current_hour in peak_hours:
                candidates.append(TopicCandidate(
                    category="routine_care",
                    content_hint="现在是主人通常活跃的时间",
                    score=0.35,
                    source_key="schedule_peak",
                ))

        return candidates

    def _generate_activity_comments(self, visual_obs: list["VisualObservation"]) -> list[TopicCandidate]:
        """Generate candidates from recent visual observations of user activity."""
        if not visual_obs:
            return []

        candidates = []

        # Detect sustained usage of same app
        app_counts: dict[str, int] = {}
        for obs in visual_obs[:5]:
            if obs.active_app:
                app_counts[obs.active_app] = app_counts.get(obs.active_app, 0) + 1

        for app, count in app_counts.items():
            if count >= 3:
                candidates.append(TopicCandidate(
                    category="activity_comment",
                    content_hint=f"你一直在用{app}",
                    score=0.55,
                    source_key=f"app_{app}",
                ))

        # Detect app switch
        if len(visual_obs) >= 2:
            newest = visual_obs[0]
            previous = visual_obs[1]
            if (
                newest.active_app
                and previous.active_app
                and newest.active_app != previous.active_app
                and newest.screen_type != previous.screen_type
            ):
                candidates.append(TopicCandidate(
                    category="activity_comment",
                    content_hint=f"你刚从{previous.active_app}切到{newest.active_app}",
                    score=0.4,
                    source_key=f"switch_{newest.active_app}",
                ))

        return candidates

    def _generate_mood_care(self, emotion_state: dict, patterns: list["BehaviorPattern"]) -> list[TopicCandidate]:
        """Generate candidates based on the user's energy level and mood trends."""
        candidates = []

        energy = emotion_state.get("energy", 0.5)
        if energy < 0.4:
            candidates.append(TopicCandidate(
                category="mood_care",
                content_hint="主人好像有点累",
                score=0.65,
                source_key="low_energy",
            ))

        for p in patterns:
            if p.pattern_type == "mood_trend" and p.metadata.get("has_negative_trend"):
                candidates.append(TopicCandidate(
                    category="mood_care",
                    content_hint="主人最近情绪不太好",
                    score=0.6,
                    source_key="negative_trend",
                ))

        return candidates

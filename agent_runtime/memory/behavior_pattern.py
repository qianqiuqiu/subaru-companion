"""Extract user behavior patterns from episode and visual observation data."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent_runtime.memory.episode_repository import EpisodeRepository
    from agent_runtime.memory.visual_observation_repository import VisualObservationRepository


@dataclass
class BehaviorPattern:
    pattern_type: str       # "schedule", "frequent_apps", "engagement_trend", "mood_trend"
    description: str        # Human-readable Chinese description
    confidence: float = 0.5
    metadata: dict = field(default_factory=dict)


class BehaviorPatternExtractor:
    def __init__(
        self,
        episode_repo: "EpisodeRepository",
        visual_obs_repo: "VisualObservationRepository",
    ) -> None:
        self.episode_repo = episode_repo
        self.visual_obs_repo = visual_obs_repo

    def extract_all(self, session_id: str) -> list[BehaviorPattern]:
        patterns: list[BehaviorPattern] = []
        episodes = self.episode_repo.get_recent_episodes(session_id, limit=20)

        schedule = self._extract_schedule(episodes)
        if schedule:
            patterns.append(schedule)

        apps = self._extract_frequent_apps(session_id)
        if apps:
            patterns.append(apps)

        trend = self._extract_engagement_trend(episodes)
        if trend:
            patterns.append(trend)

        mood = self._extract_mood_trend(episodes)
        if mood:
            patterns.append(mood)

        return patterns

    def _extract_schedule(self, episodes: list) -> BehaviorPattern | None:
        """Detect active hours from episode timestamps."""
        if len(episodes) < 3:
            return None

        cutoff = datetime.now() - timedelta(days=7)
        hour_counts: Counter[int] = Counter()
        for ep in episodes:
            if ep.started_at and ep.started_at > cutoff:
                hour_counts[ep.started_at.hour] += 1
            if ep.last_interaction_at and ep.last_interaction_at > cutoff:
                hour_counts[ep.last_interaction_at.hour] += 1

        if not hour_counts:
            return None

        peak_hours = [h for h, _ in hour_counts.most_common(3)]
        peak_hours.sort()

        late_night = sum(hour_counts.get(h, 0) for h in range(22, 24))
        early_morning = sum(hour_counts.get(h, 0) for h in range(0, 6))
        morning = sum(hour_counts.get(h, 0) for h in range(6, 12))
        total = sum(hour_counts.values()) or 1

        if (late_night + early_morning) / total > 0.4:
            schedule_type = "夜猫子"
        elif morning / total > 0.4:
            schedule_type = "早起型"
        else:
            schedule_type = "均匀型"

        return BehaviorPattern(
            pattern_type="schedule",
            description=f"活跃时段集中在 {', '.join(f'{h}:00' for h in peak_hours)}，{schedule_type}",
            confidence=min(0.9, len(episodes) / 10),
            metadata={"peak_hours": peak_hours, "type": schedule_type},
        )

    def _extract_frequent_apps(self, session_id: str) -> BehaviorPattern | None:
        """Get top apps from visual observation stats."""
        stats = self.visual_obs_repo.get_app_usage_stats(session_id, days=7)
        if not stats:
            return None

        top_apps = [{"app": s["app"], "count": s["count"]} for s in stats[:3]]
        desc = "、".join(f'{a["app"]}({a["count"]}次)' for a in top_apps)

        return BehaviorPattern(
            pattern_type="frequent_apps",
            description=f"常用应用：{desc}",
            confidence=0.8,
            metadata={"top_apps": top_apps},
        )

    def _extract_engagement_trend(self, episodes: list) -> BehaviorPattern | None:
        """Compare recent vs older episode engagement."""
        if len(episodes) < 4:
            return None

        recent = episodes[:3]
        older = episodes[3:6]
        if not older:
            return None

        recent_avg = sum(e.turn_count for e in recent) / len(recent)
        older_avg = sum(e.turn_count for e in older) / len(older)

        if older_avg == 0:
            trend = "stable"
        elif recent_avg > older_avg * 1.3:
            trend = "increasing"
        elif recent_avg < older_avg * 0.7:
            trend = "decreasing"
        else:
            trend = "stable"

        desc_map = {
            "increasing": "对话频率在增加，聊得越来越多",
            "decreasing": "对话频率在减少",
            "stable": "对话频率稳定",
        }

        return BehaviorPattern(
            pattern_type="engagement_trend",
            description=desc_map[trend],
            confidence=0.6,
            metadata={"trend": trend, "recent_avg": round(recent_avg, 1), "older_avg": round(older_avg, 1)},
        )

    def _extract_mood_trend(self, episodes: list) -> BehaviorPattern | None:
        """Detect dominant mood from recent episodes."""
        recent = [e for e in episodes[:5] if e.last_affect_tag]
        if len(recent) < 2:
            return None

        tag_counts = Counter(e.last_affect_tag for e in recent)
        dominant, count = tag_counts.most_common(1)[0]
        negative_tags = {"apologetic", "concerned"}
        has_negative = any(tag in tag_counts for tag in negative_tags)

        return BehaviorPattern(
            pattern_type="mood_trend",
            description=f"近期情绪以 {dominant} 为主" + ("，有消极趋势" if has_negative else ""),
            confidence=count / len(recent),
            metadata={"dominant_mood": dominant, "has_negative_trend": has_negative},
        )

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from agent_runtime.memory.models import LongTermProfile, TraitPromotion


def persona_consistency_check(fact_key: str, fact_value: str, existing_traits: dict) -> bool:
    preferences = existing_traits.get("preferences", {})
    if fact_key not in preferences:
        return True

    old_value = str(preferences[fact_key])
    contradiction_keywords = [("喜欢", "讨厌"), ("是", "不是"), ("会", "不会")]
    for positive, negative in contradiction_keywords:
        if positive in old_value and negative in fact_value:
            return False
        if negative in old_value and positive in fact_value:
            return False
    return True


class LongTermProfileRepository:
    def __init__(self, data_directory: str) -> None:
        self.data_directory = Path(data_directory)

    def _profile_path(self, session_id: str) -> Path:
        return self.data_directory / "profiles" / session_id / "long_term_profile.json"

    def load(self, session_id: str) -> LongTermProfile:
        path = self._profile_path(session_id)
        if not path.exists():
            return LongTermProfile()

        payload = json.loads(path.read_text(encoding="utf-8"))
        derived_at = payload.get("derived_at")
        return LongTermProfile(
            version=payload.get("version", 1),
            derived_at=datetime.fromisoformat(derived_at) if derived_at else None,
            user_traits=payload.get("user_traits", {}),
            relationship=payload.get("relationship", {}),
            important_events=payload.get("important_events", []),
        )

    def save(self, session_id: str, profile: LongTermProfile) -> None:
        path = self._profile_path(session_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = asdict(profile)
        payload["derived_at"] = profile.derived_at.isoformat() if profile.derived_at else None
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def propose_trait_update(self, session_id: str, promotion: TraitPromotion) -> bool:
        profile = self.load(session_id)
        traits_bucket = profile.user_traits.setdefault(promotion.proposed_trait, {})
        if not isinstance(traits_bucket, dict):
            return False
        if not persona_consistency_check(promotion.fact.fact_key, promotion.fact.fact_value, profile.user_traits):
            return False
        traits_bucket[promotion.fact.fact_key] = promotion.fact.fact_value
        profile.derived_at = datetime.now()
        self.save(session_id, profile)
        return True

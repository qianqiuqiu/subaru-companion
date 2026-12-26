import json

from agent_runtime.memory.long_term_profile import LongTermProfileRepository
from agent_runtime.memory.models import Fact, LongTermProfile, TraitPromotion


def test_load_returns_default_profile_when_missing(tmp_path):
    repo = LongTermProfileRepository(str(tmp_path))

    profile = repo.load("session_123")

    assert profile.version == 1
    assert profile.user_traits == {}
    assert profile.relationship == {}


def test_save_persists_profile_to_session_directory(tmp_path):
    repo = LongTermProfileRepository(str(tmp_path))
    profile = LongTermProfile(
        user_traits={"preferences": {"drink": "奶茶"}},
        relationship={"closeness": 0.72},
    )

    repo.save("session_123", profile)

    profile_path = tmp_path / "profiles" / "session_123" / "long_term_profile.json"
    persisted = json.loads(profile_path.read_text(encoding="utf-8"))
    assert persisted["user_traits"]["preferences"]["drink"] == "奶茶"
    assert persisted["relationship"]["closeness"] == 0.72


def test_propose_trait_update_promotes_consistent_fact(tmp_path):
    repo = LongTermProfileRepository(str(tmp_path))
    promotion = TraitPromotion(
        fact=Fact(
            session_id="session_123",
            fact_key="drink",
            fact_value="奶茶",
            confidence=0.9,
            source_episode_id="episode_123",
            mentioned_count=3,
        ),
        proposed_trait="preferences",
        confidence=0.9,
    )

    applied = repo.propose_trait_update("session_123", promotion)
    profile = repo.load("session_123")

    assert applied is True
    assert profile.user_traits["preferences"]["drink"] == "奶茶"


def test_propose_trait_update_rejects_conflicting_preference(tmp_path):
    repo = LongTermProfileRepository(str(tmp_path))
    repo.save(
        "session_123",
        LongTermProfile(user_traits={"preferences": {"drink": "喜欢奶茶"}}),
    )
    promotion = TraitPromotion(
        fact=Fact(
            session_id="session_123",
            fact_key="drink",
            fact_value="讨厌奶茶",
            confidence=0.95,
            source_episode_id="episode_123",
            mentioned_count=4,
        ),
        proposed_trait="preferences",
        confidence=0.95,
    )

    applied = repo.propose_trait_update("session_123", promotion)

    assert applied is False
    assert repo.load("session_123").user_traits["preferences"]["drink"] == "喜欢奶茶"

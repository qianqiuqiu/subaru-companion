import json
import pytest
from pathlib import Path
from tts_server.profiles import ProfileManager, ProfileInfo


@pytest.fixture
def profiles_dir(tmp_path):
    p = tmp_path / "base_cn16"
    p.mkdir()
    (p / "profile.json").write_text(
        json.dumps({"name": "Base CN16", "language": "Chinese", "description": "test"})
    )
    (p / "voice_clone_prompt.pt").write_bytes(b"fake-prompt-data")
    q = tmp_path / "incomplete"
    q.mkdir()
    (q / "profile.json").write_text(json.dumps({"name": "Incomplete"}))
    return tmp_path


def test_scan_finds_valid_profiles(profiles_dir):
    mgr = ProfileManager(profiles_dir)
    mgr.scan()
    names = mgr.list_profile_names()
    assert "base_cn16" in names
    assert "incomplete" not in names


def test_get_profile_info(profiles_dir):
    mgr = ProfileManager(profiles_dir)
    mgr.scan()
    info = mgr.get_profile_info("base_cn16")
    assert isinstance(info, ProfileInfo)
    assert info.name == "Base CN16"
    assert info.language == "Chinese"


def test_get_prompt_path(profiles_dir):
    mgr = ProfileManager(profiles_dir)
    mgr.scan()
    path = mgr.get_prompt_path("base_cn16")
    assert path.exists()
    assert path.name == "voice_clone_prompt.pt"


def test_get_missing_profile_raises(profiles_dir):
    mgr = ProfileManager(profiles_dir)
    mgr.scan()
    with pytest.raises(KeyError):
        mgr.get_prompt_path("nonexistent")


def test_rescan_picks_up_new_profiles(profiles_dir):
    mgr = ProfileManager(profiles_dir)
    mgr.scan()
    assert "new_voice" not in mgr.list_profile_names()
    nv = profiles_dir / "new_voice"
    nv.mkdir()
    (nv / "profile.json").write_text(json.dumps({"name": "New"}))
    (nv / "voice_clone_prompt.pt").write_bytes(b"data")
    mgr.scan()
    assert "new_voice" in mgr.list_profile_names()

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ProfileInfo:
    name: str
    language: str
    description: str
    directory: Path


class ProfileManager:
    def __init__(self, profiles_dir: Path | str) -> None:
        self._profiles_dir = Path(profiles_dir)
        self._profiles: dict[str, ProfileInfo] = {}

    def scan(self) -> None:
        self._profiles.clear()
        if not self._profiles_dir.is_dir():
            return
        for entry in sorted(self._profiles_dir.iterdir()):
            if not entry.is_dir():
                continue
            prompt_path = entry / "voice_clone_prompt.pt"
            profile_json_path = entry / "profile.json"
            if not prompt_path.exists():
                continue
            meta = {}
            if profile_json_path.exists():
                try:
                    meta = json.loads(profile_json_path.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    pass
            self._profiles[entry.name] = ProfileInfo(
                name=meta.get("name", entry.name),
                language=meta.get("language", "Chinese"),
                description=meta.get("description", ""),
                directory=entry,
            )

    def list_profile_names(self) -> list[str]:
        return sorted(self._profiles.keys())

    def list_profiles(self) -> list[dict]:
        return [
            {"id": pid, "name": info.name, "language": info.language, "description": info.description}
            for pid, info in sorted(self._profiles.items())
        ]

    def get_profile_info(self, profile_id: str) -> ProfileInfo:
        if profile_id not in self._profiles:
            raise KeyError(f"Profile not found: {profile_id}")
        return self._profiles[profile_id]

    def get_prompt_path(self, profile_id: str) -> Path:
        info = self.get_profile_info(profile_id)
        return info.directory / "voice_clone_prompt.pt"

from __future__ import annotations

import json
from pathlib import Path


def load_character_config() -> dict:
    config_path = Path(__file__).with_name("awa_subaru.json")
    return json.loads(config_path.read_text(encoding="utf-8"))

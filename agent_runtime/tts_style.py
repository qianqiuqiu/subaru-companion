from __future__ import annotations


DEFAULT_AFFECT_STYLE = {
    "windows_rate_delta": 0,
    "windows_volume_delta": 0,
    "qwen_speech_rate": 1.0,
    "qwen_pitch_rate": 1.0,
    "qwen_volume_delta": 0,
    "pause_ms": 250,
    "qwen_instructions": "用自然、稳定、亲近的中文语气说话。",
    "local_temperature": 0.9,
    "local_speed_factor": 1.0,
    "local_pitch_semitones": 0.0,
}

AFFECT_STYLE_OVERRIDES = {
    "warm": {
        "windows_rate_delta": -1,
        "qwen_speech_rate": 0.95,
        "qwen_pitch_rate": 1.02,
        "pause_ms": 250,
        "qwen_instructions": "用温柔、轻缓、有陪伴感的中文语气说话。",
        "local_temperature": 0.9,
        "local_speed_factor": 1.0,
    },
    "caring": {
        "windows_rate_delta": -1,
        "windows_volume_delta": -2,
        "qwen_speech_rate": 0.92,
        "qwen_pitch_rate": 0.98,
        "qwen_volume_delta": -2,
        "pause_ms": 180,
        "qwen_instructions": "用温柔、安抚、关心人的中文语气说话，停顿稍长一些。",
        "local_temperature": 0.88,
        "local_speed_factor": 0.95,
    },
    "playful": {
        "windows_rate_delta": 1,
        "windows_volume_delta": 2,
        "qwen_speech_rate": 1.15,
        "qwen_pitch_rate": 1.10,
        "qwen_volume_delta": 2,
        "pause_ms": 150,
        "qwen_instructions": "用俏皮、轻快、灵动的中文语气说话，但不要浮夸。",
        "local_temperature": 0.95,
        "local_speed_factor": 1.15,
    },
    "calm": {
        "pause_ms": 200,
        "qwen_instructions": "用平静、自然、稳定的中文语气说话。",
    },
    "focused": {
        "windows_rate_delta": 1,
        "qwen_speech_rate": 1.06,
        "qwen_pitch_rate": 0.97,
        "pause_ms": 150,
        "qwen_instructions": "用专注、清楚、利落的中文语气说话。",
        "local_temperature": 0.85,
        "local_speed_factor": 1.06,
    },
    "apologetic": {
        "windows_rate_delta": -1,
        "windows_volume_delta": -3,
        "qwen_speech_rate": 0.92,
        "qwen_pitch_rate": 0.97,
        "qwen_volume_delta": -3,
        "pause_ms": 180,
        "qwen_instructions": "用轻柔、真诚、带一点歉意的中文语气说话。",
        "local_temperature": 0.88,
        "local_speed_factor": 0.95,
    },
}


def _clamp(value: float, *, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


def resolve_tts_style(affect_tag: str, voice_profile: dict) -> dict:
    style = {**DEFAULT_AFFECT_STYLE, **AFFECT_STYLE_OVERRIDES.get(affect_tag, {})}
    base_rate = int(round(voice_profile.get("rate", 0)))
    base_volume = int(round(voice_profile.get("volume", 90)))
    base_qwen_speech_rate = float(voice_profile.get("qwen_speech_rate", 1.0))
    base_qwen_pitch_rate = float(voice_profile.get("qwen_pitch_rate", 1.0))
    base_qwen_volume = int(round(voice_profile.get("qwen_volume", base_volume)))

    return {
        "windows_rate": int(_clamp(base_rate + style["windows_rate_delta"], minimum=-10, maximum=10)),
        "windows_volume": int(_clamp(base_volume + style["windows_volume_delta"], minimum=0, maximum=100)),
        "qwen_speech_rate": _clamp(
            base_qwen_speech_rate * style["qwen_speech_rate"],
            minimum=0.5,
            maximum=2.0,
        ),
        "qwen_pitch_rate": _clamp(
            base_qwen_pitch_rate * style["qwen_pitch_rate"],
            minimum=0.5,
            maximum=2.0,
        ),
        "qwen_volume": int(_clamp(base_qwen_volume + style["qwen_volume_delta"], minimum=0, maximum=100)),
        "pause_ms": int(style["pause_ms"]),
        "qwen_instructions": style["qwen_instructions"],
        "local_temperature": _clamp(float(style["local_temperature"]), minimum=0.1, maximum=2.0),
        "local_speed_factor": _clamp(float(style["local_speed_factor"]), minimum=0.5, maximum=2.0),
        "local_pitch_semitones": _clamp(float(style["local_pitch_semitones"]), minimum=-12.0, maximum=12.0),
    }


def build_pcm_silence(*, duration_ms: int, sample_rate: int, channels: int) -> bytes:
    frame_count = max(0, int(sample_rate * (duration_ms / 1000)))
    return b"\x00\x00" * frame_count * max(1, channels)

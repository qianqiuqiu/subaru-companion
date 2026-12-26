from __future__ import annotations

import io
import json
import mimetypes
import os
import base64
import wave
from argparse import ArgumentParser
from pathlib import Path
from typing import Callable
from urllib import request


VOICE_ASSET_MANIFEST_VERSION = 1
VOICE_ASSET_MANIFEST_FILENAME = "voice-assets.json"
TTS_SETTINGS_FILENAME = "tts-settings.json"
ASR_SETTINGS_FILENAME = "asr-settings.json"
DEFAULT_QWEN_REALTIME_MODEL = "qwen3-tts-vc-realtime-latest"
DEFAULT_TTS_SETTINGS = {
    "tts_provider": "windows_fallback",
    "tts_voice_id": None,
    "tts_streaming_enabled": True,
    "tts_fallback_enabled": True,
    "tts_target_model": DEFAULT_QWEN_REALTIME_MODEL,
    "tts_local_ws_url": "ws://localhost:9100",
    "tts_local_profile": "base_cn16",
}
DEFAULT_ASR_SETTINGS = {
    "asr_provider": "dashscope",  # "dashscope" | "openai" | "disabled"
    "asr_model": "paraformer-realtime-v2",
    "asr_cloud_api_key": "",  # DashScope API key (shared with TTS if empty)
}


def _guess_mime_type(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "audio/wav"


def _list_audio_files(samples_root: Path) -> list[Path]:
    return sorted(
        path
        for path in samples_root.iterdir()
        if path.is_file() and path.suffix.lower() in {".wav", ".mp3", ".m4a", ".flac", ".ogg"}
    )


def scan_voice_samples(samples_root: str | Path, existing_manifest: dict | None = None) -> dict:
    root = Path(samples_root).resolve()
    existing_samples = {
        sample.get("path"): sample
        for sample in (existing_manifest or {}).get("samples", [])
    }
    samples = [
        {
            "path": str(path),
            "mime_type": _guess_mime_type(path),
            "transcript": existing_samples.get(str(path), {}).get("transcript"),
            "selected": existing_samples.get(str(path), {}).get("selected", False),
        }
        for path in _list_audio_files(root)
    ]
    return {
        "version": VOICE_ASSET_MANIFEST_VERSION,
        "samples_root": str(root),
        "current_voice_id": (existing_manifest or {}).get("current_voice_id"),
        "samples": samples,
    }


class VoiceAssetRepository:
    def __init__(self, data_directory: str | Path) -> None:
        self.data_directory = Path(data_directory)
        self.data_directory.mkdir(parents=True, exist_ok=True)

    @property
    def manifest_path(self) -> Path:
        return self.data_directory / VOICE_ASSET_MANIFEST_FILENAME

    @property
    def tts_settings_path(self) -> Path:
        return self.data_directory / TTS_SETTINGS_FILENAME

    @property
    def asr_settings_path(self) -> Path:
        return self.data_directory / ASR_SETTINGS_FILENAME

    def load_manifest(self) -> dict:
        if not self.manifest_path.exists():
            return {
                "version": VOICE_ASSET_MANIFEST_VERSION,
                "samples_root": "",
                "current_voice_id": None,
                "samples": [],
            }
        return json.loads(self.manifest_path.read_text(encoding="utf-8"))

    def save_manifest(self, manifest: dict) -> dict:
        payload = {
            "version": manifest.get("version", VOICE_ASSET_MANIFEST_VERSION),
            "samples_root": manifest.get("samples_root", ""),
            "current_voice_id": manifest.get("current_voice_id"),
            "samples": manifest.get("samples", []),
        }
        self.manifest_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return payload

    def load_tts_settings(self) -> dict:
        if not self.tts_settings_path.exists():
            return dict(DEFAULT_TTS_SETTINGS)
        payload = json.loads(self.tts_settings_path.read_text(encoding="utf-8"))
        return {**DEFAULT_TTS_SETTINGS, **payload}

    def save_tts_settings(self, settings: dict) -> dict:
        payload = {**DEFAULT_TTS_SETTINGS, **settings}
        self.tts_settings_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return payload

    def load_asr_settings(self) -> dict:
        if not self.asr_settings_path.exists():
            return dict(DEFAULT_ASR_SETTINGS)
        payload = json.loads(self.asr_settings_path.read_text(encoding="utf-8"))
        return {**DEFAULT_ASR_SETTINGS, **payload}

    def save_asr_settings(self, settings: dict) -> dict:
        payload = {**DEFAULT_ASR_SETTINGS, **settings}
        self.asr_settings_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return payload


def _combine_selected_wav_samples(selected_samples: list[dict]) -> bytes:
    combined_output = io.BytesIO()
    with wave.open(combined_output, "wb") as target_wav:
        params = None
        silence_frames = None
        for index, sample in enumerate(selected_samples):
            sample_path = Path(sample["path"])
            with wave.open(str(sample_path), "rb") as source_wav:
                source_params = source_wav.getparams()
                if params is None:
                    params = source_params
                    target_wav.setnchannels(source_params.nchannels)
                    target_wav.setsampwidth(source_params.sampwidth)
                    target_wav.setframerate(source_params.framerate)
                    silence_frames = b"\x00" * source_params.sampwidth * source_params.nchannels * int(
                        source_params.framerate * 0.2
                    )
                elif (
                    source_params.nchannels != params.nchannels
                    or source_params.sampwidth != params.sampwidth
                    or source_params.framerate != params.framerate
                ):
                    raise RuntimeError("Selected voice samples must share the same WAV format.")

                if index > 0 and silence_frames:
                    target_wav.writeframes(silence_frames)
                target_wav.writeframes(source_wav.readframes(source_wav.getnframes()))
    return combined_output.getvalue()


def _build_registration_bundle(selected_samples: list[dict]) -> tuple[bytes, str, str]:
    if not selected_samples:
        raise RuntimeError("No selected samples are available for voice registration.")

    transcripts = []
    for sample in selected_samples:
        transcript = (sample.get("transcript") or "").strip()
        if not transcript:
            raise RuntimeError("Selected voice samples must include transcripts before registration.")
        transcripts.append(transcript)

    first_mime_type = selected_samples[0].get("mime_type") or "audio/wav"
    if all((sample.get("mime_type") or "audio/wav") == "audio/wav" for sample in selected_samples):
        audio_bytes = _combine_selected_wav_samples(selected_samples)
        mime_type = "audio/wav"
    else:
        audio_bytes = Path(selected_samples[0]["path"]).read_bytes()
        mime_type = first_mime_type

    return audio_bytes, mime_type, "\n".join(transcripts)


def register_selected_voice(
    *,
    repository: VoiceAssetRepository,
    registrar: Callable[..., str],
    target_model: str,
    preferred_name: str,
    language: str = "zh",
) -> str:
    manifest = repository.load_manifest()
    selected_samples = [sample for sample in manifest.get("samples", []) if sample.get("selected")]
    audio_bytes, mime_type, transcript_text = _build_registration_bundle(selected_samples)

    voice_id = registrar(
        audio_bytes=audio_bytes,
        mime_type=mime_type,
        text=transcript_text,
        language=language,
        target_model=target_model,
        preferred_name=preferred_name,
    )
    if not voice_id:
        raise RuntimeError("Voice registration did not return a voice id.")

    updated_manifest = {**manifest, "current_voice_id": voice_id}
    repository.save_manifest(updated_manifest)
    repository.save_tts_settings(
        {
            "tts_provider": "qwen_realtime",
            "tts_voice_id": voice_id,
            "tts_streaming_enabled": True,
            "tts_fallback_enabled": True,
            "tts_target_model": target_model,
        }
    )
    return voice_id


def resolve_default_samples_root() -> Path:
    repo_root = Path(os.getenv("AWA_SUBARU_AGENT_ROOT", Path.cwd()))
    return (repo_root / "486V2.5声线").resolve()


def create_qwen_voice_registrar(
    *,
    api_key: str,
    customization_url: str = "https://dashscope.aliyuncs.com/api/v1/services/audio/tts/customization",
) -> Callable[..., str]:
    trimmed_api_key = api_key.strip()
    if not trimmed_api_key:
        raise RuntimeError("Missing DASHSCOPE_API_KEY for Qwen voice registration.")

    def registrar(
        *,
        audio_bytes: bytes,
        mime_type: str,
        text: str,
        language: str,
        target_model: str,
        preferred_name: str,
    ) -> str:
        data_uri = f"data:{mime_type};base64,{base64.b64encode(audio_bytes).decode('ascii')}"
        payload = {
            "model": "qwen-voice-enrollment",
            "input": {
                "action": "create",
                "target_model": target_model,
                "preferred_name": preferred_name,
                "language": language,
                "text": text,
                "audio": {"data": data_uri},
            },
        }
        encoded_payload = json.dumps(payload).encode("utf-8")
        req = request.Request(
            customization_url,
            data=encoded_payload,
            headers={
                "Authorization": f"Bearer {trimmed_api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with request.urlopen(req) as response:
                body = response.read().decode("utf-8")
        except Exception as exc:
            raise RuntimeError(f"Voice creation failed: {exc}") from exc

        try:
            parsed = json.loads(body)
            return parsed["output"]["voice"]
        except (KeyError, ValueError, TypeError) as exc:
            raise RuntimeError(f"Failed to parse voice response: {exc}") from exc

    return registrar


def transcribe_missing_samples(*, repository: VoiceAssetRepository, asr_provider, selected_only: bool = False) -> dict:
    manifest = repository.load_manifest()
    updated_samples: list[dict] = []

    for sample in manifest.get("samples", []):
        updated_sample = dict(sample)
        should_process = not updated_sample.get("transcript")
        if selected_only:
            should_process = should_process and bool(updated_sample.get("selected"))
        if should_process:
            audio_bytes = Path(updated_sample["path"]).read_bytes()
            transcript = asr_provider.transcribe(audio_bytes, mime_type=updated_sample.get("mime_type"))
            updated_sample["transcript"] = transcript.strip() or None
        updated_samples.append(updated_sample)

    updated_manifest = {**manifest, "samples": updated_samples}
    repository.save_manifest(updated_manifest)
    return updated_manifest


def main(argv: list[str] | None = None) -> int:
    parser = ArgumentParser(description="Prepare and register Awa Subaru voice assets.")
    parser.add_argument("--data-dir", default=".awa-subaru")
    parser.add_argument("--samples-dir", default=str(resolve_default_samples_root()))
    parser.add_argument("--preferred-name", default="awa-subaru")
    parser.add_argument("--target-model", default=DEFAULT_QWEN_REALTIME_MODEL)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("scan")
    transcribe_parser = subparsers.add_parser("transcribe")
    transcribe_parser.add_argument("--api-key", default=os.getenv("OPENAI_API_KEY", ""))
    transcribe_parser.add_argument("--base-url", default=os.getenv("OPENAI_BASE_URL"))
    transcribe_parser.add_argument("--model", default=os.getenv("OPENAI_ASR_MODEL", "gpt-4o-mini-transcribe"))
    transcribe_parser.add_argument("--selected-only", action="store_true")
    register_parser = subparsers.add_parser("register")
    register_parser.add_argument("--api-key", default=os.getenv("DASHSCOPE_API_KEY", ""))

    args = parser.parse_args(argv)
    repository = VoiceAssetRepository(args.data_dir)

    if args.command == "scan":
        manifest = scan_voice_samples(args.samples_dir, existing_manifest=repository.load_manifest())
        repository.save_manifest(manifest)
        print(
            json.dumps(
                {
                    "samplesRoot": manifest["samples_root"],
                    "sampleCount": len(manifest["samples"]),
                    "manifestPath": str(repository.manifest_path),
                },
                ensure_ascii=False,
            )
        )
        return 0

    if args.command == "transcribe":
        from agent_runtime.providers.openai import OpenAiAsrProvider

        updated_manifest = transcribe_missing_samples(
            repository=repository,
            asr_provider=OpenAiAsrProvider(
                api_key=args.api_key,
                base_url=args.base_url,
                model=args.model,
            ),
            selected_only=args.selected_only,
        )
        print(
            json.dumps(
                {
                    "sampleCount": len(updated_manifest["samples"]),
                    "manifestPath": str(repository.manifest_path),
                },
                ensure_ascii=False,
            )
        )
        return 0

    if args.command == "register":
        voice_id = register_selected_voice(
            repository=repository,
            registrar=create_qwen_voice_registrar(api_key=args.api_key),
            target_model=args.target_model,
            preferred_name=args.preferred_name,
        )
        print(json.dumps({"voiceId": voice_id, "settingsPath": str(repository.tts_settings_path)}, ensure_ascii=False))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())

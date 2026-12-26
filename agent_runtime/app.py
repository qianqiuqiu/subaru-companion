from __future__ import annotations

import os

from .graph.app import AgentRuntimeApp as _GraphAgentRuntimeApp
from .protocol.models import UpdateSettingsMessage, parse_input_message
from .providers import (
    FallbackChatProvider,
    FallbackEmbeddingProvider,
    MissingAsrProvider,
    OpenAiAsrProvider,
    OpenAiChatProvider,
    OpenAiEmbeddingProvider,
)
from .providers.base import ProviderConfigurationError
from .providers.self_hosted import SelfHostedChatProvider
from .providers.anthropic import AnthropicChatProvider


def _string_setting(settings: dict, *names: str) -> str:
    for name in names:
        value = settings.get(name)
        if isinstance(value, str):
            value = value.strip()
            if value:
                return value
    return ""


class AgentRuntimeApp(_GraphAgentRuntimeApp):
    def __init__(
        self,
        *,
        asr_provider=None,
        chat_provider=None,
        tts_provider=None,
        fallback_tts_provider=None,
        embedding_provider=None,
        vector_store_provider=None,
        memory_repository=None,
        knowledge_base_path: str = "knowledge",
        data_directory: str = ".awa-subaru",
    ) -> None:
        self._explicit_asr_provider = asr_provider is not None
        self._explicit_chat_provider = chat_provider is not None
        self._explicit_embedding_provider = embedding_provider is not None
        self._inference_provider_signature: tuple | None = None
        super().__init__(
            asr_provider=asr_provider,
            chat_provider=chat_provider,
            tts_provider=tts_provider,
            fallback_tts_provider=fallback_tts_provider,
            embedding_provider=embedding_provider,
            vector_store_provider=vector_store_provider,
            memory_repository=memory_repository,
            knowledge_base_path=knowledge_base_path,
            data_directory=data_directory,
        )
        self._refresh_inference_providers()

    def handle_message(self, message: dict):
        parsed = parse_input_message(message)
        result = super().handle_message(message)
        if isinstance(parsed, UpdateSettingsMessage) and self._update_affects_inference(parsed.settings):
            self._refresh_inference_providers()
        return result

    def _update_affects_inference(self, settings: dict) -> bool:
        return any(
            key
            in settings
            for key in {
                "inference_backend",
                "inferenceBackend",
                "self_hosted_base_url",
                "selfHostedBaseUrl",
                "self_hosted_model",
                "selfHostedModel",
                "self_hosted_api_key",
                "selfHostedApiKey",
                "openai_api_key",
                "openaiApiKey",
                "openai_base_url",
                "openaiBaseUrl",
                "anthropic_api_key",
                "anthropicApiKey",
                "anthropic_model",
                "anthropicModel",
                "aws_access_key",
                "awsAccessKey",
                "aws_secret_key",
                "awsSecretKey",
                "aws_region",
                "awsRegion",
            }
        )

    def _resolve_inference_config(self) -> dict:
        settings = self.settings if isinstance(self.settings, dict) else {}

        backend = _string_setting(settings, "inference_backend", "inferenceBackend")
        if not backend:
            backend = (
                os.getenv("AWA_SUBARU_INFERENCE_BACKEND", "").strip()
                or os.getenv("INFERENCE_BACKEND", "").strip()
                or "openai"
            )
        backend = backend.lower()

        openai_api_key = _string_setting(settings, "openai_api_key", "openaiApiKey")
        if not openai_api_key:
            openai_api_key = (
                os.getenv("OPENAI_API_KEY", "").strip()
                or os.getenv("AWA_SUBARU_OPENAI_API_KEY", "").strip()
            )

        return {
            "backend": backend,
            "openai_api_key": openai_api_key,
            "openai_base_url": _string_setting(settings, "openai_base_url", "openaiBaseUrl")
            or (os.getenv("OPENAI_BASE_URL") or ""),
            "openai_model": _string_setting(settings, "openai_model", "openaiModel")
            or os.getenv("OPENAI_PERSONA_MODEL", "gpt-4.1-mini"),
            "asr_model": os.getenv("OPENAI_ASR_MODEL", "gpt-4o-mini-transcribe"),
            "persona_model": os.getenv("OPENAI_PERSONA_MODEL", "gpt-4.1-mini"),
            "embedding_model": os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
            "self_hosted_base_url": _string_setting(
                settings,
                "self_hosted_base_url",
                "selfHostedBaseUrl",
            )
            or os.getenv("AWA_SUBARU_SELF_HOSTED_BASE_URL", "").strip()
            or os.getenv("SELF_HOSTED_BASE_URL", "").strip()
            or "http://127.0.0.1:8001/v1",
            "self_hosted_model": _string_setting(
                settings,
                "self_hosted_model",
                "selfHostedModel",
            )
            or os.getenv("AWA_SUBARU_SELF_HOSTED_MODEL", "").strip()
            or os.getenv("SELF_HOSTED_MODEL", "").strip()
            or "qwen3-vl-8b-instruct",
            "self_hosted_api_key": _string_setting(
                settings,
                "self_hosted_api_key",
                "selfHostedApiKey",
            )
            or os.getenv("AWA_SUBARU_SELF_HOSTED_API_KEY", "").strip()
            or os.getenv("SELF_HOSTED_API_KEY", "").strip(),
            "anthropic_api_key": _string_setting(
                settings,
                "anthropic_api_key",
                "anthropicApiKey",
            )
            or os.getenv("ANTHROPIC_API_KEY", "").strip(),
            "anthropic_model": _string_setting(
                settings,
                "anthropic_model",
                "anthropicModel",
            )
            or os.getenv("ANTHROPIC_PERSONA_MODEL", "").strip()
            or "claude-haiku-4-5-20251001",
            "aws_access_key": _string_setting(
                settings,
                "aws_access_key",
                "awsAccessKey",
            )
            or os.getenv("AWS_ACCESS_KEY_ID", "").strip(),
            "aws_secret_key": _string_setting(
                settings,
                "aws_secret_key",
                "awsSecretKey",
            )
            or os.getenv("AWS_SECRET_ACCESS_KEY", "").strip(),
            "aws_region": _string_setting(
                settings,
                "aws_region",
                "awsRegion",
            )
            or os.getenv("AWS_DEFAULT_REGION", "").strip()
            or "us-east-1",
        }

    def _build_inference_signature(self, config: dict) -> tuple:
        chat_signature = ("explicit", self.chat_provider.__class__.__name__)
        asr_signature = ("explicit", self.asr_provider.__class__.__name__)
        embedding_signature = ("explicit", self.embedding_provider.__class__.__name__)

        if not self._explicit_chat_provider:
            if config["backend"] == "anthropic":
                chat_signature = (
                    "anthropic",
                    config["aws_access_key"],
                    config["aws_secret_key"],
                    config["aws_region"],
                    config["anthropic_model"],
                )
            elif config["backend"] == "self_hosted":
                chat_signature = (
                    "self_hosted",
                    config["self_hosted_base_url"],
                    config["self_hosted_model"],
                    config["self_hosted_api_key"],
                )
            elif config["openai_api_key"]:
                chat_signature = (
                    "openai",
                    config["openai_api_key"],
                    config["openai_base_url"],
                    config["openai_model"],
                )
            else:
                chat_signature = ("fallback",)

        if not self._explicit_asr_provider:
            if config["openai_api_key"]:
                asr_signature = (
                    "openai",
                    config["openai_api_key"],
                    config["openai_base_url"],
                    config["asr_model"],
                )
            else:
                asr_signature = ("missing",)

        if not self._explicit_embedding_provider:
            if config["openai_api_key"]:
                embedding_signature = (
                    "openai",
                    config["openai_api_key"],
                    config["openai_base_url"],
                    config["embedding_model"],
                )
            else:
                embedding_signature = ("fallback",)

        return (chat_signature, asr_signature, embedding_signature)

    def _refresh_inference_providers(self) -> None:
        config = self._resolve_inference_config()
        signature = self._build_inference_signature(config)
        if signature == self._inference_provider_signature:
            return

        # Set embedding provider BEFORE _configure_runtime so the vector
        # store (rebuilt inside _configure_runtime) picks up the new provider.
        # Use dedicated EMBEDDING_API_KEY if set; otherwise fall back to local
        # hashing.  Don't reuse OPENAI_API_KEY — the chat endpoint (Volcengine,
        # Bedrock, etc.) may not support embedding models.
        if not self._explicit_embedding_provider:
            embedding_api_key = os.getenv("EMBEDDING_API_KEY", "").strip()
            embedding_base_url = os.getenv("EMBEDDING_BASE_URL") or None
            if embedding_api_key:
                self.embedding_provider = OpenAiEmbeddingProvider(
                    api_key=embedding_api_key,
                    base_url=embedding_base_url,
                    model=config["embedding_model"],
                )
            else:
                self.embedding_provider = FallbackEmbeddingProvider()

        if not self._explicit_chat_provider:
            if config["backend"] == "anthropic":
                try:
                    self.chat_provider = AnthropicChatProvider(
                        aws_access_key=config["aws_access_key"],
                        aws_secret_key=config["aws_secret_key"],
                        aws_region=config["aws_region"],
                        model=config["anthropic_model"],
                    )
                except ProviderConfigurationError:
                    self.chat_provider = FallbackChatProvider()
            elif config["backend"] == "self_hosted":
                self.chat_provider = SelfHostedChatProvider(
                    base_url=config["self_hosted_base_url"],
                    model=config["self_hosted_model"],
                    api_key=config["self_hosted_api_key"] or None,
                )
            elif config["openai_api_key"]:
                self.chat_provider = OpenAiChatProvider(
                    api_key=config["openai_api_key"],
                    base_url=config["openai_base_url"] or None,
                    model=config["openai_model"],
                )
            else:
                self.chat_provider = FallbackChatProvider()

        self._inference_provider_signature = signature
        # _configure_runtime rebuilds the graph and calls _configure_asr_provider
        # (which reads asr_settings from disk). We must set the ASR provider
        # AFTER _configure_runtime so env-based config takes precedence over
        # the on-disk default ("dashscope") when no ASR settings have been saved.
        self._configure_runtime(str(self.data_directory))

        if not self._explicit_asr_provider:
            self.asr_provider = (
                OpenAiAsrProvider(
                    api_key=config["openai_api_key"],
                    base_url=config["openai_base_url"] or None,
                    model=config["asr_model"],
                )
                if config["openai_api_key"]
                else MissingAsrProvider()
            )


__all__ = ["AgentRuntimeApp"]

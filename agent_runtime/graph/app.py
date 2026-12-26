from __future__ import annotations

import base64
import inspect
import os
import re
import sys
import time
from pathlib import Path
from uuid import uuid4

import chromadb


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from agent_runtime.character.loader import load_character_config
from agent_runtime.context import (
    InputEnvelope, TurnOrganizer, TurnPlan, TurnMode, VisualFocusState, VisualUnderstanding,
    arbitrate_inputs,
    build_context_envelope, build_conversation_bridge, build_visual_bridge, should_allow_capture,
)
from agent_runtime.memory.repository import SqliteMemoryRepository
from agent_runtime.protocol.models import (
    CancelTurnMessage,
    HealthCheckMessage,
    InitializeMessage,
    ProactiveTriggerMessage,
    SubmitToolResultMessage,
    SubmitContextMessage,
    UpdateSettingsMessage,
    parse_input_message,
)
from agent_runtime.providers import (
    ChatProvider,
    DashScopeAsrProvider,
    FallbackChatProvider,
    FallbackEmbeddingProvider,
    IncrementalStreamingTtsProvider,
    MissingAsrProvider,
    OpenAiAsrProvider,
    OpenAiChatProvider,
    OpenAiEmbeddingProvider,
    ProviderConfigurationError,
    QwenRealtimeTtsProvider,
    StreamingChatProvider,
    StreamingTtsProvider,
    WindowsTtsProvider,
)
from agent_runtime.providers.fallback import pick_affect_tag
from agent_runtime.providers.qwen_local_tts import QwenLocalTtsProvider
from agent_runtime.sidecar import SidecarManager
from agent_runtime.retrieval import ChromaLoreVectorStoreProvider
from agent_runtime.streaming_text import NaturalPauseSegmenter
from agent_runtime.tts_style import build_pcm_silence, resolve_tts_style
from agent_runtime.memory.behavior_pattern import BehaviorPatternExtractor
from agent_runtime.memory.fact_graph import FactGraphRepository
from agent_runtime.proactive.evaluator import evaluate_proactive_trigger
from agent_runtime.proactive.prompt_builder import build_proactive_system_addendum
from agent_runtime.proactive.topic_selector import record_proactive_topic
from agent_runtime.voice_assets import VoiceAssetRepository

from .state import AgentGraphState

_MEMORY_TAG_PATTERN = r"<memory>[\s\S]*?</memory>|<memory>[\s\S]*$"

_STAGE_DIRECTION_RE = re.compile(
    r"[（(][^）)]{1,20}[）)]"   # （偷笑）(小声) etc.
    r"|"
    r"\*[^*]{1,20}\*"          # *笑了笑* etc.
    r"|"
    + _MEMORY_TAG_PATTERN +      # LLM fact extraction block
    r"|"
    r"[\U0001F600-\U0001F64F\U0001F300-\U0001F5FF\U0001F680-\U0001F6FF\U0001F900-\U0001F9FF\U00002702-\U000027B0\U0000FE00-\U0000FE0F\U0001FA00-\U0001FA6F\U0001FA70-\U0001FAFF\U00002600-\U000026FF\U0000200D\U00002B50]+"  # emoji
)


def _strip_stage_directions(text: str) -> str:
    """Remove parenthetical actions, *actions*, and emoji from reply text."""
    cleaned = _STAGE_DIRECTION_RE.sub("", text)
    # Collapse multiple spaces / leading trailing whitespace
    cleaned = re.sub(r"[ 　]+", " ", cleaned).strip()
    # Remove leftover empty punctuation pairs
    cleaned = re.sub(r"^\s*[，。、！？…～~]+", "", cleaned).strip()
    return cleaned


_MEMORY_SEGMENT_RE = re.compile(_MEMORY_TAG_PATTERN)


def _strip_memory_from_segment(segment: str) -> str:
    """Strip ``<memory>`` block fragments from a TTS segment."""
    cleaned = _MEMORY_SEGMENT_RE.sub("", segment).strip()
    return cleaned


def _build_audio_stream_started_event(
    *, stream_id: str, sample_rate: int, channels: int, encoding: str, mood_tag: str,
) -> dict:
    """Build an ``audio_stream_started`` protocol event."""
    return {
        "type": "audio_stream_started",
        "streamId": stream_id,
        "sampleRate": sample_rate,
        "channels": channels,
        "encoding": encoding,
        "moodTag": mood_tag,
    }


def _build_audio_chunk_event(*, stream_id: str, sequence: int, chunk: bytes) -> dict:
    """Build an ``audio_chunk`` protocol event."""
    return {
        "type": "audio_chunk",
        "streamId": stream_id,
        "sequence": sequence,
        "audioBase64": base64.b64encode(chunk).decode("ascii"),
    }


INITIAL_CLOSENESS = 0.52
INITIAL_ENERGY = 0.6
INITIAL_FOCUS = 0.62
CLOSENESS_WARM_DELTA = 0.05
CLOSENESS_DEFAULT_DELTA = 0.01
ENERGY_PLAYFUL_DELTA = 0.08
ENERGY_APOLOGETIC_DELTA = -0.03
ENERGY_DEFAULT_DELTA = 0.02
FOCUS_FAILED_DELTA = -0.12
FOCUS_FOCUSED_DELTA = 0.06
FOCUS_DEFAULT_DELTA = 0.01

_LLM_SUMMARY_INTERVAL = 5  # Generate LLM summary every N turns


def create_initial_emotion_state() -> dict:
    return {
        "closeness": INITIAL_CLOSENESS,
        "energy": INITIAL_ENERGY,
        "focus": INITIAL_FOCUS,
        "mood_tag": "calm",
    }


def derive_emotion_state(current: dict, *, user_text: str, affect_tag: str, provider_failed: bool = False) -> dict:
    closeness_delta = CLOSENESS_WARM_DELTA if affect_tag in {"warm", "caring"} else CLOSENESS_DEFAULT_DELTA
    if affect_tag == "playful":
        energy_delta = ENERGY_PLAYFUL_DELTA
    elif affect_tag == "apologetic":
        energy_delta = ENERGY_APOLOGETIC_DELTA
    else:
        energy_delta = ENERGY_DEFAULT_DELTA
    focus_delta = FOCUS_FAILED_DELTA if provider_failed else FOCUS_DEFAULT_DELTA
    if affect_tag == "focused":
        focus_delta = FOCUS_FOCUSED_DELTA

    def clamp(value: float) -> float:
        return max(0.0, min(1.0, value))

    mood_tag = "calm"
    if provider_failed:
        mood_tag = "concerned"
    elif affect_tag == "warm":
        mood_tag = "warm"
    elif affect_tag == "caring":
        mood_tag = "focused"
    elif "晚安" in user_text or "早点睡" in user_text:
        mood_tag = "sleepy"
    elif affect_tag == "playful":
        mood_tag = "playful"

    return {
        "closeness": clamp(current.get("closeness", INITIAL_CLOSENESS) + closeness_delta),
        "energy": clamp(current.get("energy", INITIAL_ENERGY) + energy_delta),
        "focus": clamp(current.get("focus", INITIAL_FOCUS) + focus_delta),
        "mood_tag": mood_tag,
    }


def _latest_event(context_events: list[dict], event_type: str) -> dict | None:
    for event in reversed(context_events):
        if event.get("type") == event_type:
            return event
    return None


def _normalize_utterance(state: AgentGraphState) -> dict | None:
    context_events = state.get("context_events", [])
    user_text_event = _latest_event(context_events, "user_text")
    if user_text_event:
        return {
            "source": "text",
            "text": user_text_event["text"].strip(),
            "timestamp": user_text_event["timestamp"],
        }

    speech_event = _latest_event(context_events, "user_speech_transcript")
    if speech_event:
        return {
            "source": "voice",
            "text": speech_event["text"].strip(),
            "timestamp": speech_event["timestamp"],
        }

    if _latest_event(context_events, "screen_snapshot") or _latest_event(context_events, "active_app_context"):
        return {
            "source": "screen",
            "text": "请结合我当前屏幕上的内容和窗口上下文继续陪我。",
            "timestamp": context_events[-1]["timestamp"] if context_events else 0,
        }

    return None


def _build_retrieval_query(utterance: dict, context_events: list[dict]) -> str:
    parts = [utterance.get("text", "")]
    active_context = _latest_event(context_events, "active_app_context")
    if active_context:
        if active_context.get("app_name"):
            parts.append(active_context["app_name"])
        if active_context.get("window_title"):
            parts.append(active_context["window_title"])
    return "\n".join(part for part in parts if part).strip()


def _append_event(state: AgentGraphState, event: dict) -> list[dict]:
    return [*state.get("emitted_events", []), event]


def _persist_turn(memory_repository, **kwargs) -> None:
    signature = inspect.signature(memory_repository.persist_turn)
    if "turn_id" in signature.parameters:
        memory_repository.persist_turn(**kwargs)
        return

    kwargs_without_turn_id = dict(kwargs)
    kwargs_without_turn_id.pop("turn_id", None)
    memory_repository.persist_turn(**kwargs_without_turn_id)


def _prepare_memory_for_turn(memory_repository, *, session_id: str, utterance_text: str) -> None:
    prepare = getattr(memory_repository, "prepare_for_turn", None)
    if callable(prepare):
        prepare(session_id, utterance_text)


def _retrieve_referenced_past(memory_repository, *, session_id: str, query: str, current_episode_id: str) -> list[dict]:
    retrieve = getattr(memory_repository, "retrieve_referenced_past", None)
    if callable(retrieve):
        return retrieve(session_id, query, current_episode_id)
    return []


class AgentRuntimeApp:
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
        self.knowledge_base_path = str(Path(knowledge_base_path).resolve())
        self.character_config = load_character_config()
        self.settings: dict = {}
        self.tts_settings: dict = {}

        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        openai_base_url = os.getenv("OPENAI_BASE_URL") or None
        dashscope_api_key = os.getenv("DASHSCOPE_API_KEY", "").strip()
        asr_model = os.getenv("OPENAI_ASR_MODEL", "gpt-4o-mini-transcribe")
        persona_model = os.getenv("OPENAI_PERSONA_MODEL", "gpt-4.1-mini")
        embedding_model = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
        embedding_api_key = os.getenv("EMBEDDING_API_KEY", "").strip()
        embedding_base_url = os.getenv("EMBEDDING_BASE_URL") or None
        qwen_tts_model = os.getenv("QWEN_TTS_REALTIME_MODEL", "qwen3-tts-vc-realtime-latest")

        self._owns_memory_repository = memory_repository is None
        self.memory_repository = memory_repository
        if embedding_provider:
            self.embedding_provider = embedding_provider
        elif embedding_api_key:
            # Dedicated embedding endpoint configured — use it.
            self.embedding_provider = OpenAiEmbeddingProvider(
                api_key=embedding_api_key,
                base_url=embedding_base_url,
                model=embedding_model,
            )
        else:
            # No dedicated embedding config — use local fallback.
            # Don't reuse OPENAI_API_KEY: that endpoint (e.g. Volcengine,
            # Bedrock) may not support the embedding model.
            self.embedding_provider = FallbackEmbeddingProvider()
        self._owns_asr_provider = asr_provider is None
        self._openai_api_key = api_key
        self._openai_base_url = openai_base_url
        # Default ASR from env: prefer DashScope, fall back to OpenAI, then missing.
        # Will be reconfigured when asr_settings arrive via update_settings.
        if asr_provider is not None:
            self.asr_provider = asr_provider
        elif dashscope_api_key:
            self.asr_provider = DashScopeAsrProvider(api_key=dashscope_api_key, model="paraformer-realtime-v2")
        elif api_key:
            self.asr_provider = OpenAiAsrProvider(api_key=api_key, base_url=openai_base_url, model=asr_model)
        else:
            self.asr_provider = MissingAsrProvider()
        self.chat_provider = chat_provider or (
            OpenAiChatProvider(
                api_key=api_key,
                base_url=openai_base_url,
                model=persona_model,
            )
            if api_key
            else FallbackChatProvider()
        )
        self._owns_tts_provider = tts_provider is None
        self._owns_fallback_tts_provider = fallback_tts_provider is None
        self._dashscope_api_key = dashscope_api_key
        self._qwen_tts_model = qwen_tts_model
        self.tts_provider = tts_provider
        self.fallback_tts_provider = fallback_tts_provider
        self._owns_vector_store_provider = vector_store_provider is None
        self.vector_store_provider = vector_store_provider
        self._checkpointer_context = None
        self._checkpointer = None
        self.graph = None
        self._sidecar_manager: SidecarManager | None = None
        self.pending_turns: dict[str, AgentGraphState] = {}
        self.runtime_config: dict[str, float] = {}
        self._visual_focus_states: dict[str, VisualFocusState] = {}
        self._configure_runtime(data_directory)

    def handle_message(self, message: dict):
        parsed = parse_input_message(message)

        if isinstance(parsed, InitializeMessage):
            if parsed.episode_idle_split_hours is not None:
                self.settings["episode_idle_split_hours"] = parsed.episode_idle_split_hours
            if Path(parsed.data_directory).resolve() != self.data_directory.resolve():
                self._configure_runtime(
                    parsed.data_directory,
                    episode_idle_split_hours=parsed.episode_idle_split_hours,
                )
            elif parsed.episode_idle_split_hours is not None:
                self._reconfigure_episode_idle_split_hours(parsed.episode_idle_split_hours)
            return [
                {
                    "type": "state_updated",
                    "state": "idle",
                    "moodTag": "calm",
                    "hint": "安和昴已经在桌面上陪你了。",
                }
            ]

        if isinstance(parsed, HealthCheckMessage):
            return [{"type": "health_status", "healthy": True, "detail": "langgraph-runtime-ready"}]

        if isinstance(parsed, UpdateSettingsMessage):
            self.settings.update(parsed.settings)
            tts_settings = {
                key: value
                for key, value in parsed.settings.items()
                if key
                in {
                    "tts_provider",
                    "tts_voice_id",
                    "tts_cloud_api_key",
                    "tts_streaming_enabled",
                    "tts_fallback_enabled",
                    "tts_target_model",
                    "tts_local_ws_url",
                    "tts_local_profile",
                    "tts_local_model_path",
                }
            }
            if tts_settings:
                self.tts_settings = self.voice_asset_repository.save_tts_settings(
                    {
                        **self.voice_asset_repository.load_tts_settings(),
                        **tts_settings,
                    }
                )
                self._configure_tts_providers()
            asr_settings = {
                key: value
                for key, value in parsed.settings.items()
                if key in {"asr_provider", "asr_model", "asr_cloud_api_key"}
            }
            if asr_settings:
                self.asr_settings = self.voice_asset_repository.save_asr_settings(
                    {**self.voice_asset_repository.load_asr_settings(), **asr_settings}
                )
                self._configure_asr_provider()
            if "episode_idle_split_hours" in parsed.settings:
                configured_hours = parsed.settings["episode_idle_split_hours"]
                if isinstance(configured_hours, (int, float)):
                    self._reconfigure_episode_idle_split_hours(float(configured_hours))
            audition_text = parsed.settings.get("tts_audition_text")
            if audition_text and isinstance(audition_text, str) and audition_text.strip():
                return self._perform_tts_audition(audition_text.strip())
            return [{"type": "health_status", "healthy": True, "detail": "settings-updated"}]

        if isinstance(parsed, CancelTurnMessage):
            return [{"type": "state_updated", "state": "idle", "moodTag": "calm", "hint": "这次先停在这里。"}]

        if isinstance(parsed, ProactiveTriggerMessage):
            return self._handle_proactive_trigger(parsed)

        if isinstance(parsed, SubmitContextMessage):
            input_state: AgentGraphState = {
                "session_id": parsed.session_id,
                "turn_id": parsed.turn_id,
                "context_events": [
                    event.model_dump(mode="python", by_alias=False) for event in parsed.events
                ],
                "audio_input": parsed.audio_input.model_dump(mode="python", by_alias=False)
                if parsed.audio_input
                else None,
                "emitted_events": [],
                "error": None,
                "error_provider": None,
                "recoverable": True,
            }
            preprocessed = self._preprocess_turn_for_decision(input_state)
            if preprocessed.get("error"):
                return self._handle_error(preprocessed).get("emitted_events", [])

            preprocessed = self._organize_turn_pre_graph(preprocessed)

            decision_events = self._maybe_request_screen_capture(preprocessed)
            if decision_events is not None:
                return decision_events

            _stream = self._should_stream_turn()
            _log(f"[LATENCY] should_stream_turn={_stream} (chat={type(self.chat_provider).__name__}, tts={type(self.tts_provider).__name__})")
            if _stream:
                return self._handle_streaming_turn(preprocessed)

            final_state = self.graph.invoke(
                preprocessed,
                config={"configurable": {"thread_id": parsed.session_id}},
            )
            return final_state.get("emitted_events", [])

        if isinstance(parsed, SubmitToolResultMessage):
            pending_state = self.pending_turns.pop(parsed.turn_id, None)
            if not pending_state:
                return [
                    {
                        "type": "error_state",
                        "state": "error",
                        "message": "Missing pending tool turn.",
                        "recoverable": True,
                    }
                ]

            resumed_state = self._apply_tool_result(
                pending_state=pending_state,
                payload=parsed.payload.model_dump(mode="python", by_alias=False) if parsed.payload else None,
                error=parsed.error,
            )
            final_state = self.graph.invoke(
                resumed_state,
                config={"configurable": {"thread_id": parsed.session_id}},
            )
            return final_state.get("emitted_events", [])

        return [{"type": "error_state", "state": "error", "message": "Unsupported message type.", "recoverable": True}]

    # ------------------------------------------------------------------ proactive
    def _handle_proactive_trigger(self, trigger: ProactiveTriggerMessage) -> list[dict]:
        """Evaluate a proactive trigger and optionally generate a reply."""
        session_id = trigger.session_id

        snapshot = self.memory_repository.load_snapshot(session_id)
        facts = self.memory_repository.fact_repo.get_active_facts(session_id)
        emotion = snapshot.get("emotion_state", create_initial_emotion_state())

        # Extract behavior patterns and visual observations for smart topic selection
        patterns = []
        visual_obs = []
        try:
            extractor = BehaviorPatternExtractor(
                self.memory_repository.episode_repo,
                self.memory_repository.visual_obs_repo,
            )
            patterns = extractor.extract_all(session_id)

            # Update behavioral patterns in profile (non-critical)
            if patterns:
                profile = self.memory_repository.profile_repo.load(session_id)
                profile.user_traits["behavioral_patterns"] = {
                    p.pattern_type: {"description": p.description, "metadata": p.metadata}
                    for p in patterns
                }
                self.memory_repository.profile_repo.save(session_id, profile)
        except Exception as exc:
            _log(f"[WARN] behavioral pattern extraction failed (non-fatal): {exc}")

        try:
            visual_obs = self.memory_repository.visual_obs_repo.get_recent(session_id, limit=5)
        except Exception as exc:
            _log(f"[WARN] visual observation retrieval failed (non-fatal): {exc}")

        # Gather related facts from Fact Graph for topic combinations
        graph_related: dict[str, str] = {}
        if self.fact_graph:
            for fact in facts[:5]:
                try:
                    for r in self.fact_graph.find_related(fact, limit=1):
                        if r["fact_key"] not in graph_related:
                            graph_related[r["fact_key"]] = r["fact_value"]
                except Exception:
                    pass

        decision = evaluate_proactive_trigger(
            trigger_kind=trigger.trigger_kind,
            context=trigger.context,
            memory_snapshot=snapshot,
            facts=facts,
            emotion_state=emotion,
            patterns=patterns,
            visual_obs=visual_obs,
            session_id=session_id,
            related_facts=graph_related or None,
        )

        if not decision.should_speak:
            return [{"type": "health_status", "healthy": True, "detail": f"proactive-suppressed:{decision.reason}"}]

        _log(f"[PROACTIVE] {decision.trigger_kind}: {decision.topic_hint}")

        # Build character config with proactive addendum
        character_config = dict(self.character_config)
        character_config["voice_profile"] = self._build_voice_profile(character_config["voice_profile"])
        addendum = build_proactive_system_addendum(decision.trigger_kind, decision.topic_hint)
        character_config["proactive_addendum"] = addendum

        proactive_utterance = {"text": "", "source": "proactive"}

        try:
            reply = self.chat_provider.generate_reply(
                utterance=proactive_utterance,
                context_events=[],
                character=character_config,
                memory_snapshot=snapshot,
                retrieval_context=[],
                emotion_state=emotion,
            )
        except Exception as exc:
            _log(f"[PROACTIVE] generate_reply failed: {exc}")
            return [{"type": "health_status", "healthy": True, "detail": f"proactive-error:{exc}"}]

        reply_text = reply.get("text", "").strip()
        if not reply_text:
            return [{"type": "health_status", "healthy": True, "detail": "proactive-empty-reply"}]

        affect_tag = reply.get("affect_tag", "warm")
        mood_tag = "warm" if affect_tag == "warm" else "focused"
        events: list[dict] = [
            {"type": "state_updated", "state": "thinking", "moodTag": mood_tag, "hint": reply_text},
        ]

        # TTS synthesis (non-streaming, reuse audition-style direct call)
        try:
            voice_profile = character_config["voice_profile"]
            if isinstance(self.tts_provider, StreamingTtsProvider):
                stream_result = self.tts_provider.synthesize_stream(
                    text=reply_text,
                    affect_tag=affect_tag,
                    voice_profile=voice_profile,
                )
                stream_id = stream_result.stream_id or f"{trigger.trigger_id}-tts"
                events.append(_build_audio_stream_started_event(
                    stream_id=stream_id,
                    sample_rate=stream_result.sample_rate,
                    channels=stream_result.channels,
                    encoding=stream_result.encoding,
                    mood_tag=mood_tag,
                ))
                for seq, chunk in enumerate(stream_result.chunks):
                    events.append(_build_audio_chunk_event(
                        stream_id=stream_id,
                        sequence=seq,
                        chunk=chunk,
                    ))
                events.append({"type": "audio_stream_finished", "streamId": stream_id})
        except Exception as exc:
            _log(f"[PROACTIVE] TTS failed (text-only fallback): {exc}")

        events.append({"type": "state_updated", "state": "idle", "moodTag": mood_tag, "hint": reply_text})

        # Persist to memory
        try:
            _persist_turn(
                self.memory_repository,
                session_id=session_id,
                turn_id=trigger.trigger_id,
                utterance={"text": "[主动发起]"},
                reply=reply,
                emotion_state=emotion,
            )
        except Exception as exc:
            _log(f"[PROACTIVE] persist_turn failed: {exc}")

        # Record topic for diversity penalty in future selections
        record_proactive_topic(session_id, decision.trigger_kind, decision.topic_hint)

        return events

    def _should_stream_turn(self) -> bool:
        return isinstance(self.chat_provider, StreamingChatProvider) and isinstance(
            self.tts_provider, IncrementalStreamingTtsProvider
        )

    def _build_graph(self):
        graph = StateGraph(AgentGraphState)
        graph.add_node("resolve_input", self._resolve_input)
        graph.add_node("transcribe_audio", self._transcribe_audio)
        graph.add_node("load_memory", self._load_memory)
        graph.add_node("analyze_visual", self._analyze_visual)
        graph.add_node("arbitrate_inputs", self._arbitrate_inputs)
        graph.add_node("load_character_config", self._load_character_config)
        graph.add_node("retrieve_lore", self._retrieve_lore)
        graph.add_node("generate_reply", self._generate_reply)
        graph.add_node("synthesize_tts", self._synthesize_tts)
        graph.add_node("persist_turn", self._persist_turn_node)
        graph.add_node("emit_idle", self._emit_idle)
        graph.add_node("handle_error", self._handle_error)

        graph.add_edge(START, "resolve_input")
        graph.add_conditional_edges(
            "resolve_input",
            self._route_after_resolve_input,
            {
                "transcribe_audio": "transcribe_audio",
                "load_memory": "load_memory",
                "handle_error": "handle_error",
            },
        )
        graph.add_conditional_edges(
            "transcribe_audio",
            self._route_after_error_check("load_memory"),
            {
                "load_memory": "load_memory",
                "handle_error": "handle_error",
            },
        )
        graph.add_conditional_edges(
            "load_memory",
            self._route_after_error_check("analyze_visual"),
            {
                "analyze_visual": "analyze_visual",
                "handle_error": "handle_error",
            },
        )
        graph.add_edge("analyze_visual", "arbitrate_inputs")
        graph.add_edge("arbitrate_inputs", "load_character_config")
        graph.add_conditional_edges(
            "load_character_config",
            self._route_after_character,
            {
                "retrieve_lore": "retrieve_lore",
                "generate_reply": "generate_reply",
                "handle_error": "handle_error",
            },
        )
        graph.add_conditional_edges(
            "retrieve_lore",
            self._route_after_error_check("generate_reply"),
            {
                "generate_reply": "generate_reply",
                "handle_error": "handle_error",
            },
        )
        graph.add_conditional_edges(
            "generate_reply",
            self._route_after_error_check("synthesize_tts"),
            {
                "synthesize_tts": "synthesize_tts",
                "handle_error": "handle_error",
            },
        )
        graph.add_conditional_edges(
            "synthesize_tts",
            self._route_after_error_check("persist_turn"),
            {
                "persist_turn": "persist_turn",
                "handle_error": "handle_error",
            },
        )
        graph.add_conditional_edges(
            "persist_turn",
            self._route_after_error_check("emit_idle"),
            {
                "emit_idle": "emit_idle",
                "handle_error": "handle_error",
            },
        )
        graph.add_edge("emit_idle", END)
        graph.add_edge("handle_error", END)

        return graph.compile(checkpointer=self._checkpointer, name="awa-subaru-agent-graph")

    def _configure_runtime(self, data_directory: str, episode_idle_split_hours: float | None = None) -> None:
        self.data_directory = Path(data_directory)
        self.data_directory.mkdir(parents=True, exist_ok=True)
        self.voice_asset_repository = VoiceAssetRepository(self.data_directory)
        self.tts_settings = self.voice_asset_repository.load_tts_settings()
        self.asr_settings = self.voice_asset_repository.load_asr_settings()
        resolved_idle_split_hours = self._resolve_episode_idle_split_hours(episode_idle_split_hours)
        self.runtime_config["episode_idle_split_hours"] = resolved_idle_split_hours

        if self._owns_memory_repository:
            self.memory_repository = SqliteMemoryRepository(
                str(self.data_directory / "memory.sqlite"),
                episode_idle_split_hours=resolved_idle_split_hours,
            )
        elif hasattr(self.memory_repository, "episode_idle_split_hours"):
            setattr(self.memory_repository, "episode_idle_split_hours", resolved_idle_split_hours)

        if self._owns_vector_store_provider:
            self.vector_store_provider = ChromaLoreVectorStoreProvider(
                knowledge_base_path=self.knowledge_base_path,
                persist_directory=str(self.data_directory / "chroma"),
                embedding_provider=self.embedding_provider,
                memory_repository=self.memory_repository,
                lore_manifest=self.character_config.get("lore_manifest", []),
            )

        # Fact Graph for embedding-based relation discovery
        try:
            chroma_client = chromadb.PersistentClient(path=str(self.data_directory / "chroma"))
            self.fact_graph: FactGraphRepository | None = FactGraphRepository(
                chroma_client, self.embedding_provider,
            )
        except Exception:
            self.fact_graph = None

        if self._checkpointer_context is not None:
            self._checkpointer_context.__exit__(None, None, None)

        self._checkpointer_context = SqliteSaver.from_conn_string(
            str(self.data_directory / "langgraph-checkpoints.sqlite")
        )
        self._checkpointer = self._checkpointer_context.__enter__()
        self._configure_asr_provider()
        self._configure_tts_providers()
        self.graph = self._build_graph()

    def _configure_asr_provider(self) -> None:
        if not self._owns_asr_provider:
            return

        configured_provider = self.asr_settings.get("asr_provider", "dashscope")
        configured_model = self.asr_settings.get("asr_model", "paraformer-realtime-v2")

        # API key priority: ASR-specific key → TTS cloud key → env var
        effective_key = (
            self.asr_settings.get("asr_cloud_api_key", "").strip()
            or self.tts_settings.get("tts_cloud_api_key", "").strip()
            or self._dashscope_api_key
        )

        if configured_provider == "dashscope" and effective_key:
            self.asr_provider = DashScopeAsrProvider(
                api_key=effective_key,
                model=configured_model,
            )
        elif configured_provider == "openai" and self._openai_api_key:
            self.asr_provider = OpenAiAsrProvider(
                api_key=self._openai_api_key,
                base_url=self._openai_base_url,
                model=configured_model if "whisper" in configured_model or "transcribe" in configured_model else "gpt-4o-mini-transcribe",
            )
        else:
            self.asr_provider = MissingAsrProvider()

    def _configure_tts_providers(self) -> None:
        if self._owns_tts_provider:
            configured_provider = self.tts_settings.get("tts_provider")
            configured_voice_id = self.tts_settings.get("tts_voice_id")

            effective_api_key = (
                self.tts_settings.get("tts_cloud_api_key", "").strip()
                or self._dashscope_api_key
            )
            if configured_provider == "qwen_realtime" and configured_voice_id and effective_api_key:
                self._shutdown_sidecar()
                self.tts_provider = QwenRealtimeTtsProvider(
                    api_key=effective_api_key,
                    voice_id=configured_voice_id,
                    # Don't pass tts_target_model — that's the LOCAL model name
                    # (e.g. qwen3-tts-12hz-1.7b). The cloud realtime provider
                    # uses its own default (qwen3-tts-vc-realtime-2026-01-15).
                )
            elif configured_provider == "qwen_local":
                ws_url = self.tts_settings.get("tts_local_ws_url", "ws://localhost:9100")
                profile = self.tts_settings.get("tts_local_profile", "base_cn16")
                self._ensure_sidecar(ws_url)
                self.tts_provider = QwenLocalTtsProvider(ws_url=ws_url, default_profile=profile)
            else:
                self._shutdown_sidecar()
                self.tts_provider = WindowsTtsProvider()

        if self._owns_fallback_tts_provider:
            fallback_enabled = self.tts_settings.get("tts_fallback_enabled", False)
            if not fallback_enabled or isinstance(self.tts_provider, WindowsTtsProvider):
                self.fallback_tts_provider = None
            else:
                self.fallback_tts_provider = WindowsTtsProvider()

    def _ensure_sidecar(self, ws_url: str) -> None:
        import os
        model_path = (
            self.tts_settings.get("tts_local_model_path", "").strip()
            or os.getenv("AWA_TTS_MODEL_PATH", "")
        )
        profiles_dir = os.getenv("AWA_TTS_PROFILES_DIR", "")
        if not profiles_dir:
            default_dir = self.data_directory / "profiles"
            bundled_dir = Path(__file__).resolve().parent.parent / "character" / "voices"
            if default_dir.is_dir() and any(default_dir.iterdir()):
                profiles_dir = str(default_dir)
            elif bundled_dir.is_dir() and any(bundled_dir.iterdir()):
                profiles_dir = str(bundled_dir)
            else:
                profiles_dir = str(default_dir)
        backend = os.getenv("AWA_TTS_BACKEND", "vllm_direct")
        if not model_path:
            return
        if self._sidecar_manager is None or self._sidecar_manager._ws_url != ws_url:
            self._shutdown_sidecar()
            self._sidecar_manager = SidecarManager(
                ws_url=ws_url,
                model_path=model_path,
                profiles_dir=profiles_dir,
                default_profile=self.tts_settings.get("tts_local_profile", "base_cn16"),
                backend=backend,
            )
        try:
            self._sidecar_manager.ensure_running()
        except (TimeoutError, RuntimeError) as exc:
            import logging
            logging.getLogger(__name__).warning("Sidecar start failed: %s", exc)

    def _shutdown_sidecar(self) -> None:
        if self._sidecar_manager is not None:
            self._sidecar_manager.shutdown()
            self._sidecar_manager = None

    def _resolve_episode_idle_split_hours(self, explicit_value: float | None = None) -> float:
        if explicit_value is not None:
            return float(explicit_value)
        configured_value = self.settings.get("episode_idle_split_hours")
        if isinstance(configured_value, (int, float)):
            return float(configured_value)
        return 4.0

    def _reconfigure_episode_idle_split_hours(self, idle_split_hours: float) -> None:
        self.settings["episode_idle_split_hours"] = idle_split_hours
        self._configure_runtime(
            str(self.data_directory),
            episode_idle_split_hours=idle_split_hours,
        )

    def _analyze_visual(self, state: AgentGraphState) -> AgentGraphState:
        turn_plan = state.get("turn_plan") or {}
        try:
            turn_mode = TurnMode(turn_plan.get("turn_mode", "chat_turn"))
        except ValueError:
            turn_mode = TurnMode.CHAT

        screen_snapshot = None
        for event in reversed(state.get("context_events", [])):
            if event.get("type") == "screen_snapshot":
                screen_snapshot = event
                break

        if not screen_snapshot:
            return {}

        analyze_fn = getattr(self.chat_provider, "analyze_screen", None)
        if not callable(analyze_fn):
            return {}


        vu = VisualUnderstanding(analyzer=self.chat_provider)
        visual_focus = state.get("visual_focus") or {}
        result = vu.analyze(
            turn_mode=turn_mode,
            user_intent=turn_plan.get("primary_user_intent", ""),
            image_base64=screen_snapshot.get("image_base64"),
            mime_type=screen_snapshot.get("mime_type"),
            previous_visual_summary=visual_focus.get("last_visual_summary"),
        )
        return {"visual_analysis": result} if result else {}

    def _arbitrate_inputs(self, state: AgentGraphState) -> AgentGraphState:
        turn_plan = state.get("turn_plan") or {}
        try:
            turn_mode = TurnMode(turn_plan.get("turn_mode", "chat_turn"))
        except ValueError:
            turn_mode = TurnMode.CHAT

        events = state.get("context_events", [])
        has_text = any(e.get("type") == "user_text" for e in events)
        has_speech = any(e.get("type") == "user_speech_transcript" for e in events)
        has_screen = any(e.get("type") == "screen_snapshot" for e in events)
        text_ts = None
        speech_ts = None
        for e in events:
            if e.get("type") == "user_text":
                text_ts = int(e.get("timestamp", 0))
            if e.get("type") == "user_speech_transcript":
                speech_ts = int(e.get("timestamp", 0))


        result = arbitrate_inputs(
            turn_mode=turn_mode, has_text=has_text, has_speech=has_speech,
            has_screen=has_screen, text_timestamp=text_ts, speech_timestamp=speech_ts,
        )
        return {"input_arbitration": result}

    def _route_after_error_check(self, success_target: str):
        def route(state: AgentGraphState) -> str:
            return "handle_error" if state.get("error") else success_target

        return route

    def _prepare_streaming_state(self, state: AgentGraphState) -> AgentGraphState:
        _t0 = time.perf_counter()
        resolved = {**state, **self._resolve_input(state)}
        if resolved.get("error"):
            return resolved

        resolved = self._organize_turn_pre_graph(resolved)
        _log(f"[LATENCY]   resolve_input + organize: {(time.perf_counter()-_t0)*1000:.0f}ms")

        _t1 = time.perf_counter()
        resolved = {**resolved, **self._load_memory(resolved)}
        _log(f"[LATENCY]   load_memory: {(time.perf_counter()-_t1)*1000:.0f}ms")
        if resolved.get("error"):
            return resolved

        _t2 = time.perf_counter()
        resolved = {**resolved, **self._analyze_visual(resolved)}
        resolved = {**resolved, **self._arbitrate_inputs(resolved)}
        _log(f"[LATENCY]   analyze_visual + arbitrate: {(time.perf_counter()-_t2)*1000:.0f}ms")

        _t3 = time.perf_counter()
        resolved = {**resolved, **self._load_character_config(resolved)}
        _log(f"[LATENCY]   load_character_config: {(time.perf_counter()-_t3)*1000:.0f}ms")
        if resolved.get("error"):
            return resolved

        _t4 = time.perf_counter()
        resolved = {**resolved, **self._retrieve_lore(resolved)}
        _log(f"[LATENCY]   retrieve_lore: {(time.perf_counter()-_t4)*1000:.0f}ms")
        _log(f"[LATENCY]   prepare_streaming_state 总计: {(time.perf_counter()-_t0)*1000:.0f}ms")

        return resolved

    def _handle_streaming_turn(self, state: AgentGraphState):
        _t_turn = time.perf_counter()
        prepared_state = self._prepare_streaming_state(state)
        if prepared_state.get("error"):
            _log(f"[LATENCY] ⚠ prepare_streaming_state 返回错误: {prepared_state.get('error')}")
            for event in self._handle_error(prepared_state).get("emitted_events", []):
                yield event
            return
        _log(f"[LATENCY] prepare 成功, utterance={prepared_state.get('utterance', {}).get('text', '')[:50]!r}, has_visual={bool(prepared_state.get('visual_analysis'))}")

        mood_tag = "focused"
        segmenter = NaturalPauseSegmenter()
        accumulated_reply_text = ""
        completed_reply: dict | None = None
        stream_session = None
        chunk_sequence = 0
        affect_tag = pick_affect_tag(prepared_state["utterance"]["text"])
        _first_token_logged = False
        _first_segment_logged = False
        _first_audio_logged = False

        for event in prepared_state.get("emitted_events", []):
            yield event

        try:
            # Emit speaking state early so the UI updates immediately,
            # but defer the TTS WebSocket connection until the first text
            # segment is ready.  This avoids the server closing an idle
            # WebSocket when the LLM is slow to produce its first token.
            yield {
                "type": "state_updated",
                "state": "speaking",
                "moodTag": mood_tag,
                "hint": "我边想边轻声和你说。",
            }

            def _lazy_open_stream():
                """Open the TTS stream on first use (lazy).

                Returns the opened session and yields the
                ``audio_stream_started`` event that must be forwarded to
                the caller.
                """
                nonlocal stream_session
                if stream_session is not None:
                    return  # already opened
                _t_tts_open = time.perf_counter()
                _log("[LATENCY] tts open_stream 开始连接 (lazy)...")
                stream_session = self.tts_provider.open_stream(
                    affect_tag=affect_tag,
                    voice_profile=prepared_state["character_config"]["voice_profile"],
                )
                _log(f"[LATENCY] tts open_stream: {(time.perf_counter()-_t_tts_open)*1000:.0f}ms")

            stream_semantic_kwargs = {}
            if prepared_state.get("turn_plan"):
                stream_semantic_kwargs["turn_plan"] = prepared_state["turn_plan"]
            if prepared_state.get("visual_analysis"):
                stream_semantic_kwargs["visual_analysis"] = prepared_state["visual_analysis"]
            if prepared_state.get("input_arbitration"):
                stream_semantic_kwargs["input_arbitration"] = prepared_state["input_arbitration"]
            _log(f"[LATENCY] LLM stream_reply 开始请求...")
            _t_llm = time.perf_counter()
            for stream_event in self.chat_provider.stream_reply(
                utterance=prepared_state["utterance"],
                context_events=prepared_state.get("context_events", []),
                character=prepared_state["character_config"],
                memory_snapshot=prepared_state["memory_snapshot"],
                retrieval_context=prepared_state.get("retrieval_context", []),
                emotion_state=prepared_state["emotion_state"],
                **stream_semantic_kwargs,
            ):
                if stream_event.get("type") == "text_delta":
                    if not _first_token_logged:
                        _log(f"[LATENCY] LLM 首token: {(time.perf_counter()-_t_llm)*1000:.0f}ms (从turn开始: {(time.perf_counter()-_t_turn)*1000:.0f}ms)")
                        _first_token_logged = True
                    delta = stream_event.get("delta", "")
                    accumulated_reply_text += delta
                    for segment in segmenter.push(delta):
                        # Strip any <memory> block fragments from TTS segments
                        segment = _strip_memory_from_segment(segment)
                        if not segment:
                            continue
                        if not _first_segment_logged:
                            _first_segment_logged = True
                        # Lazy-open the TTS WebSocket on the first segment
                        if stream_session is None:
                            _lazy_open_stream()
                            yield _build_audio_stream_started_event(
                                stream_id=stream_session.stream_id,
                                sample_rate=stream_session.sample_rate,
                                channels=stream_session.channels,
                                encoding=stream_session.encoding,
                                mood_tag=mood_tag,
                            )
                        _t_tts_seg = time.perf_counter()
                        for audio_event in self._emit_incremental_audio_chunks(
                            stream_session,
                            segment,
                            affect_tag=affect_tag,
                            voice_profile=prepared_state["character_config"]["voice_profile"],
                            start_sequence=chunk_sequence,
                        ):
                            if not _first_audio_logged:
                                _log(f"[LATENCY] 首个音频chunk: (从turn开始: {(time.perf_counter()-_t_turn)*1000:.0f}ms)")
                                _first_audio_logged = True
                            yield audio_event
                            chunk_sequence += 1
                        _log(f"[LATENCY]   TTS段合成 \"{segment[:15]}...\": {(time.perf_counter()-_t_tts_seg)*1000:.0f}ms")
                    continue

                if stream_event.get("type") == "completed":
                    _log(f"[LATENCY] LLM 完成: {(time.perf_counter()-_t_llm)*1000:.0f}ms, 全文={len(accumulated_reply_text)}字")
                    completed_reply = stream_event["reply"]
                    affect_tag = completed_reply.get("affect_tag", affect_tag)
                    accumulated_reply_text = completed_reply.get("text", accumulated_reply_text).strip()

            for segment in segmenter.finish():
                # Strip any <memory> block fragments from TTS segments
                segment = _strip_memory_from_segment(segment)
                if not segment:
                    continue
                # Lazy-open if all text arrived in a single flush
                if stream_session is None:
                    _lazy_open_stream()
                    yield _build_audio_stream_started_event(
                        stream_id=stream_session.stream_id,
                        sample_rate=stream_session.sample_rate,
                        channels=stream_session.channels,
                        encoding=stream_session.encoding,
                        mood_tag=mood_tag,
                    )
                for audio_event in self._emit_incremental_audio_chunks(
                    stream_session,
                    segment,
                    affect_tag=affect_tag,
                    voice_profile=prepared_state["character_config"]["voice_profile"],
                    start_sequence=chunk_sequence,
                ):
                    yield audio_event
                    chunk_sequence += 1

            # If the stream was never opened (LLM returned no text at all),
            # skip the TTS finish/cleanup path entirely.
            if stream_session is not None:
                _t_fin = time.perf_counter()
                for chunk in stream_session.finish():
                    yield _build_audio_chunk_event(
                        stream_id=stream_session.stream_id,
                        sequence=chunk_sequence,
                        chunk=chunk,
                    )
                    chunk_sequence += 1
                _log(f"[LATENCY] TTS finish: {(time.perf_counter()-_t_fin)*1000:.0f}ms")
                _log(f"[LATENCY] === 整轮总耗时: {(time.perf_counter()-_t_turn)*1000:.0f}ms, 共{chunk_sequence}个audio chunks ===")
                yield {"type": "audio_stream_finished", "streamId": stream_session.stream_id}
            else:
                _log("[LATENCY] === LLM未产生文本，跳过TTS ===")
        except ProviderConfigurationError as exc:
            _log(f"[LATENCY] ⚠ 流式TTS配置错误: {exc}")
            if stream_session is not None:
                stream_session.cancel()
            for event in self._fallback_streaming_turn(
                prepared_state=prepared_state,
                error_message=str(exc),
                stream_id=stream_session.stream_id if stream_session is not None else None,
            ):
                yield event
            return
        except Exception as exc:
            _log(f"[LATENCY] ⚠ 流式回复异常: {type(exc).__name__}: {exc}")
            if stream_session is not None:
                stream_session.cancel()
            for event in self._fallback_streaming_turn(
                prepared_state=prepared_state,
                error_message=f"流式回复失败：{exc}",
                stream_id=stream_session.stream_id if stream_session is not None else None,
            ):
                yield event
            return

        if not completed_reply:
            completed_reply = {
                "text": accumulated_reply_text,
                "affect_tag": affect_tag,
                "memory_writes": {},
            }

        persist_state = {
            **prepared_state,
            "reply": completed_reply,
            "reply_text": completed_reply["text"],
            "affect_tag": completed_reply["affect_tag"],
        }
        persisted = self._persist_turn_node(persist_state)
        if persisted.get("error"):
            for event in self._handle_error({**persist_state, **persisted}).get("emitted_events", []):
                yield event
            return

        for event in self._emit_idle({**persist_state, **persisted}).get("emitted_events", []):
            yield event

    def _emit_incremental_audio_chunks(
        self,
        stream_session,
        text_segment: str,
        *,
        affect_tag: str,
        voice_profile: dict,
        start_sequence: int,
    ):
        sequence = start_sequence
        for chunk in stream_session.append_text_segment(text_segment):
            yield _build_audio_chunk_event(
                stream_id=stream_session.stream_id,
                sequence=sequence,
                chunk=chunk,
            )
            sequence += 1

        pause_ms = resolve_tts_style(affect_tag, voice_profile)["pause_ms"]
        if pause_ms > 0:
            yield _build_audio_chunk_event(
                stream_id=stream_session.stream_id,
                sequence=sequence,
                chunk=build_pcm_silence(
                    duration_ms=pause_ms,
                    sample_rate=stream_session.sample_rate,
                    channels=stream_session.channels,
                ),
            )

    def _fallback_streaming_turn(
        self,
        *,
        prepared_state: AgentGraphState,
        error_message: str,
        stream_id: str | None,
    ):
        _log(f"[LATENCY] 进入fallback路径: {error_message}")
        fallback_stream_id = stream_id or f"{prepared_state['turn_id']}-tts-{uuid4().hex[:8]}"
        yield {
            "type": "audio_stream_failed",
            "streamId": fallback_stream_id,
            "message": error_message,
            "recoverable": True,
        }

        if isinstance(self.chat_provider, ChatProvider):
            reply = self.chat_provider.generate_reply(
                utterance=prepared_state["utterance"],
                context_events=prepared_state.get("context_events", []),
                character=prepared_state["character_config"],
                memory_snapshot=prepared_state["memory_snapshot"],
                retrieval_context=prepared_state.get("retrieval_context", []),
                emotion_state=prepared_state["emotion_state"],
            )
        else:
            reply = {
                "text": "抱歉，语音服务暂时不可用……",
                "affect_tag": "apologetic",
                "memory_writes": {},
            }

        fallback_state = {
            **prepared_state,
            "reply": reply,
            "reply_text": reply["text"],
            "affect_tag": reply["affect_tag"],
        }

        # Try fallback TTS; if unavailable or failing, show text-only reply
        audio_emitted = False
        if self.fallback_tts_provider:
            try:
                audio_result = self.fallback_tts_provider.synthesize(
                    text=fallback_state["reply_text"],
                    affect_tag=fallback_state["affect_tag"],
                    voice_profile=fallback_state["character_config"]["voice_profile"],
                )
                yield {
                    "type": "state_updated",
                    "state": "speaking",
                    "moodTag": "warm" if fallback_state["affect_tag"] == "warm" else "focused",
                    "hint": "我继续把这句话说完。",
                }
                yield {
                    "type": "audio_ready",
                    "audioBase64": audio_result["audio_base64"],
                    "durationMs": audio_result["duration_ms"],
                    "moodTag": "warm" if fallback_state["affect_tag"] == "warm" else "focused",
                }
                audio_emitted = True
            except Exception as exc:
                _log(f"[WARN] fallback TTS synthesis failed (non-fatal): {exc}")

        if not audio_emitted:
            # No audio available — show text reply as a hint so user at least sees the response
            yield {
                "type": "state_updated",
                "state": "cooldown",
                "moodTag": "warm" if fallback_state["affect_tag"] == "warm" else "calm",
                "hint": fallback_state["reply_text"],
            }

        persisted = self._persist_turn_node(fallback_state)
        if persisted.get("error"):
            for event in self._handle_error({**fallback_state, **persisted}).get("emitted_events", []):
                yield event
            return

        for event in self._emit_idle({**fallback_state, **persisted}).get("emitted_events", []):
            yield event

    def _route_after_resolve_input(self, state: AgentGraphState) -> str:
        if state.get("error"):
            return "handle_error"
        if state.get("audio_input") and not state.get("utterance", {}).get("text"):
            return "transcribe_audio"
        return "load_memory"

    def _route_after_character(self, state: AgentGraphState) -> str:
        if state.get("error"):
            return "handle_error"
        return "retrieve_lore"

    def _resolve_input(self, state: AgentGraphState) -> AgentGraphState:
        envelope = build_context_envelope(state.get("context_events", []))
        utterance = envelope.get("primary_utterance") or _normalize_utterance(state)
        if not utterance and not state.get("audio_input"):
            return {
                "error": "没有收到可以处理的输入。",
                "error_provider": None,
                "recoverable": True,
            }

        resolved_utterance = utterance or {"source": "voice", "text": "", "timestamp": 0}
        if resolved_utterance.get("text"):
            _prepare_memory_for_turn(
                self.memory_repository,
                session_id=state["session_id"],
                utterance_text=resolved_utterance["text"],
            )

        return {
            "context_envelope": envelope,
            "utterance": resolved_utterance,
            "ui_state": "thinking",
            "emitted_events": _append_event(
                state,
                {
                    "type": "state_updated",
                    "state": "thinking",
                    "moodTag": "focused",
                    "hint": "在想怎么回应你。",
                },
            ),
        }

    def _transcribe_audio(self, state: AgentGraphState) -> AgentGraphState:
        audio_input = state.get("audio_input")
        if not audio_input:
            return {}

        try:
            transcript = self.asr_provider.transcribe(
                base64.b64decode(audio_input["audio_base64"]),
                mime_type=audio_input.get("mime_type"),
            ).strip()
        except ProviderConfigurationError as exc:
            return {
                "error": str(exc),
                "error_provider": exc.provider,
                "recoverable": True,
            }
        except Exception as exc:
            return {
                "error": f"语音转写失败：{exc}",
                "error_provider": "asr",
                "recoverable": True,
            }

        if not transcript:
            return {
                "error": "没有听清楚这次语音，可以再说一次吗？",
                "error_provider": "asr",
                "recoverable": True,
            }

        utterance = dict(state.get("utterance", {}))
        utterance["text"] = transcript
        utterance["timestamp"] = utterance.get("timestamp") or 0
        utterance["source"] = "voice"

        return {
            "utterance": utterance,
            "context_envelope": build_context_envelope(
                [
                    *state.get("context_events", []),
                    {
                        "type": "user_speech_transcript",
                        "text": transcript,
                        "origin": "asr",
                        "timestamp": utterance["timestamp"],
                    },
                ]
            ),
            "context_events": [
                *state.get("context_events", []),
                {
                    "type": "user_speech_transcript",
                    "text": transcript,
                    "origin": "asr",
                    "timestamp": utterance["timestamp"],
                },
            ],
        }

    def _load_memory(self, state: AgentGraphState) -> AgentGraphState:
        # Reuse pre-loaded snapshot from _organize_turn_pre_graph if available
        snapshot = state.get("memory_snapshot")
        if not snapshot:
            snapshot = self.memory_repository.load_snapshot(state["session_id"])
        current_episode_id = snapshot.get("current_episode_id", "")
        utterance_text = state.get("utterance", {}).get("text", "")
        referenced_past = []
        if current_episode_id and utterance_text:
            referenced_past = _retrieve_referenced_past(
                self.memory_repository,
                session_id=state["session_id"],
                query=utterance_text,
                current_episode_id=current_episode_id,
            )
        if referenced_past:
            snapshot = {
                **snapshot,
                "referenced_past": referenced_past,
            }

        # Query visual memory archive when user references past screen content
        if utterance_text:
            visual_refs = self.memory_repository.retrieve_visual_context(
                state["session_id"], utterance_text,
            )
            if visual_refs:
                snapshot = {
                    **snapshot,
                    "referenced_visual": visual_refs,
                }

        # Embedding-based fact retrieval: use Fact Graph to find semantically
        # relevant facts for the current utterance, merge into user_facts.
        # Falls back to the existing bigram matching in select_relevant.
        if self.fact_graph and utterance_text:
            try:
                semantic_hits = self.fact_graph.find_related_by_query(
                    state["session_id"], utterance_text, limit=3,
                )
                if semantic_hits:
                    enriched_facts = dict(snapshot.get("user_facts", {}))
                    for hit in semantic_hits:
                        if hit["fact_key"] not in enriched_facts:
                            enriched_facts[hit["fact_key"]] = hit["fact_value"]
                    snapshot = {**snapshot, "user_facts": enriched_facts}
            except Exception:
                pass  # Fall back to existing bigram-based retrieval

        # Enrich with Fact Graph relations (for proactive use, NOT injected into prompt)
        if self.fact_graph:
            user_facts = snapshot.get("user_facts", {})
            related_facts: dict[str, str] = {}
            for key, value in user_facts.items():
                from agent_runtime.memory.models import Fact
                dummy = Fact(fact_key=key, fact_value=value, session_id=state["session_id"])
                try:
                    for r in self.fact_graph.find_related(dummy, limit=2):
                        if r["fact_key"] not in user_facts and r["fact_key"] not in related_facts:
                            related_facts[r["fact_key"]] = r["fact_value"]
                except Exception:
                    pass
            if related_facts:
                snapshot = {**snapshot, "related_facts": related_facts}

        return {
            "memory_snapshot": snapshot,
            "emotion_state": snapshot.get("emotion_state", create_initial_emotion_state()),
        }

    def _load_character_config(self, _state: AgentGraphState) -> AgentGraphState:
        character_config = dict(self.character_config)
        character_config["voice_profile"] = self._build_voice_profile(character_config["voice_profile"])
        return {"character_config": character_config}

    def _build_voice_profile(self, base_voice_profile: dict) -> dict:
        voice_profile = dict(base_voice_profile)
        if self.tts_settings.get("tts_voice_id"):
            voice_profile["qwen_voice_id"] = self.tts_settings["tts_voice_id"]
        if self.tts_settings.get("tts_target_model"):
            voice_profile["qwen_target_model"] = self.tts_settings["tts_target_model"]
        return voice_profile

    def _perform_tts_audition(self, text: str) -> list[dict]:
        voice_profile = self._build_voice_profile(
            self.character_config.get("voice_profile", {})
        )
        affect_tag = "calm"

        if self.tts_provider is None:
            return [
                {"type": "error_state", "state": "error", "message": "TTS provider 未配置", "recoverable": True},
                {"type": "state_updated", "state": "idle", "moodTag": "calm"},
            ]

        try:
            if isinstance(self.tts_provider, StreamingTtsProvider):
                result = self.tts_provider.synthesize_stream(
                    text=text, affect_tag=affect_tag, voice_profile=voice_profile,
                )
                events: list[dict] = [
                    _build_audio_stream_started_event(
                        stream_id=result.stream_id,
                        sample_rate=result.sample_rate,
                        channels=result.channels,
                        encoding=result.encoding,
                        mood_tag="calm",
                    )
                ]
                for seq, chunk in enumerate(result.chunks):
                    events.append(_build_audio_chunk_event(
                        stream_id=result.stream_id,
                        sequence=seq,
                        chunk=chunk,
                    ))
                events.append({"type": "audio_stream_finished", "streamId": result.stream_id})
            else:
                audio_result = self.tts_provider.synthesize(
                    text=text, affect_tag=affect_tag, voice_profile=voice_profile,
                )
                events = [
                    {
                        "type": "audio_ready",
                        "audioBase64": audio_result["audio_base64"],
                        "durationMs": audio_result["duration_ms"],
                        "moodTag": "calm",
                    }
                ]
        except Exception as exc:
            return [
                {"type": "error_state", "state": "error", "message": f"试听失败: {exc}", "recoverable": True},
                {"type": "state_updated", "state": "idle", "moodTag": "calm"},
            ]

        events.append({"type": "state_updated", "state": "idle", "moodTag": "calm", "hint": "试听完毕。"})
        return events

    def _retrieve_lore(self, state: AgentGraphState) -> AgentGraphState:
        query = _build_retrieval_query(state["utterance"], state.get("context_events", []))
        try:
            retrieval_context = self.vector_store_provider.retrieve(query=query, limit=4)
        except Exception as exc:
            # Lore retrieval is supplementary — log the failure and continue
            # without retrieval context rather than aborting the entire turn.
            _log(f"[WARN] 设定检索失败 (non-fatal): {exc}")
            return {"retrieval_context": []}

        return {"retrieval_context": retrieval_context}

    def _generate_reply(self, state: AgentGraphState) -> AgentGraphState:
        turn_semantic_kwargs = {}
        if state.get("turn_plan"):
            turn_semantic_kwargs["turn_plan"] = state["turn_plan"]
        if state.get("visual_analysis"):
            turn_semantic_kwargs["visual_analysis"] = state["visual_analysis"]
        if state.get("input_arbitration"):
            turn_semantic_kwargs["input_arbitration"] = state["input_arbitration"]
        try:
            reply = self.chat_provider.generate_reply(
                utterance=state["utterance"],
                context_events=state.get("context_events", []),
                character=state["character_config"],
                memory_snapshot=state["memory_snapshot"],
                retrieval_context=state.get("retrieval_context", []),
                emotion_state=state["emotion_state"],
                **turn_semantic_kwargs,
            )
        except ProviderConfigurationError as exc:
            return {
                "error": str(exc),
                "error_provider": exc.provider,
                "recoverable": True,
            }
        except Exception as exc:
            return {
                "error": f"角色生成失败：{exc}",
                "error_provider": "persona",
                "recoverable": True,
            }

        reply["text"] = _strip_stage_directions(reply["text"])
        return {
            "reply": reply,
            "reply_text": reply["text"],
            "affect_tag": reply["affect_tag"],
        }

    def _synthesize_tts(self, state: AgentGraphState) -> AgentGraphState:
        stream_id = f"{state['turn_id']}-tts-{uuid4().hex[:8]}"
        mood_tag = "warm" if state["affect_tag"] == "warm" else "focused"
        emitted = _append_event(
            state,
            {
                "type": "state_updated",
                "state": "speaking",
                "moodTag": mood_tag,
                "hint": "我在你耳边回应你。",
            },
        )
        try:
            if isinstance(self.tts_provider, StreamingTtsProvider):
                stream_result = self.tts_provider.synthesize_stream(
                    text=state["reply_text"],
                    affect_tag=state["affect_tag"],
                    voice_profile=state["character_config"]["voice_profile"],
                )
                emitted.append(
                    _build_audio_stream_started_event(
                        stream_id=stream_result.stream_id or stream_id,
                        sample_rate=stream_result.sample_rate,
                        channels=stream_result.channels,
                        encoding=stream_result.encoding,
                        mood_tag=mood_tag,
                    )
                )
                for sequence, chunk in enumerate(stream_result.chunks):
                    emitted.append(
                        _build_audio_chunk_event(
                            stream_id=stream_result.stream_id or stream_id,
                            sequence=sequence,
                            chunk=chunk,
                        )
                    )
                emitted.append(
                    {
                        "type": "audio_stream_finished",
                        "streamId": stream_result.stream_id or stream_id,
                    }
                )
                return {
                    "audio_result": {
                        "stream_id": stream_result.stream_id or stream_id,
                        "encoding": stream_result.encoding,
                    },
                    "emitted_events": emitted,
                }
        except ProviderConfigurationError as exc:
            if self.fallback_tts_provider and self.tts_settings.get("tts_fallback_enabled", True):
                return self._emit_fallback_audio(
                    state=state,
                    emitted=emitted,
                    mood_tag=mood_tag,
                    stream_id=stream_id,
                    error_message=str(exc),
                )
            return {
                "error": str(exc),
                "error_provider": exc.provider,
                "recoverable": True,
            }
        except Exception as exc:
            if self.fallback_tts_provider and self.tts_settings.get("tts_fallback_enabled", True):
                return self._emit_fallback_audio(
                    state=state,
                    emitted=emitted,
                    mood_tag=mood_tag,
                    stream_id=stream_id,
                    error_message=f"实时语音播报失败：{exc}",
                )
            return {
                "error": f"语音播报失败：{exc}",
                "error_provider": "tts",
                "recoverable": True,
            }

        try:
            audio_result = self.tts_provider.synthesize(
                text=state["reply_text"],
                affect_tag=state["affect_tag"],
                voice_profile=state["character_config"]["voice_profile"],
            )
        except ProviderConfigurationError as exc:
            return {
                "error": str(exc),
                "error_provider": exc.provider,
                "recoverable": True,
            }
        except Exception as exc:
            return {
                "error": f"语音播报失败：{exc}",
                "error_provider": "tts",
                "recoverable": True,
            }

        emitted.append(
            {
                "type": "audio_ready",
                "audioBase64": audio_result["audio_base64"],
                "durationMs": audio_result["duration_ms"],
                "moodTag": mood_tag,
            }
        )
        return {
            "audio_result": audio_result,
            "emitted_events": emitted,
        }

    def _emit_fallback_audio(
        self,
        *,
        state: AgentGraphState,
        emitted: list[dict],
        mood_tag: str,
        stream_id: str,
        error_message: str,
    ) -> AgentGraphState:
        emitted.append(
            {
                "type": "audio_stream_failed",
                "streamId": stream_id,
                "message": error_message,
                "recoverable": True,
            }
        )
        try:
            audio_result = self.fallback_tts_provider.synthesize(
                text=state["reply_text"],
                affect_tag=state["affect_tag"],
                voice_profile=state["character_config"]["voice_profile"],
            )
        except ProviderConfigurationError as exc:
            return {
                "error": str(exc),
                "error_provider": exc.provider,
                "recoverable": True,
            }
        except Exception as exc:
            return {
                "error": f"语音播报失败：{exc}",
                "error_provider": "tts",
                "recoverable": True,
            }

        emitted.append(
            {
                "type": "audio_ready",
                "audioBase64": audio_result["audio_base64"],
                "durationMs": audio_result["duration_ms"],
                "moodTag": mood_tag,
            }
        )
        return {
            "audio_result": audio_result,
            "emitted_events": emitted,
        }

    def _persist_turn_node(self, state: AgentGraphState) -> AgentGraphState:
        emotion_state = derive_emotion_state(
            state.get("emotion_state", create_initial_emotion_state()),
            user_text=state["utterance"]["text"],
            affect_tag=state["affect_tag"],
        )
        try:
            _persist_turn(
                self.memory_repository,
                session_id=state["session_id"],
                turn_id=state["turn_id"],
                utterance=state["utterance"],
                reply=state["reply"],
                emotion_state=emotion_state,
            )
        except Exception as exc:
            return {
                "error": f"记忆写回失败：{exc}",
                "error_provider": "persona",
                "recoverable": True,
            }

        # Index new facts into the Fact Graph for relation discovery
        if self.fact_graph:
            memory_writes = state.get("reply", {}).get("memory_writes", {})
            for fact_key in (memory_writes.get("user_facts", {}) or {}):
                try:
                    fact = self.memory_repository.fact_repo.get(state["session_id"], fact_key)
                    if fact:
                        self.fact_graph.index_fact(fact)
                except Exception:
                    pass

        # Archive visual analysis to long-term storage (NOT injected into prompts)
        visual_analysis = state.get("visual_analysis")
        if visual_analysis:
            app_context = None
            for event in reversed(state.get("context_events", [])):
                if event.get("type") == "active_app_context":
                    app_context = event
                    break
            try:
                self.memory_repository.persist_visual_observation(
                    session_id=state["session_id"],
                    turn_id=state["turn_id"],
                    visual_analysis=visual_analysis,
                    app_context=app_context,
                )
            except Exception as exc:
                _log(f"[WARN] persist visual observation failed (non-fatal): {exc}")

        # Update visual focus state
        session_id = state["session_id"]
        turn_plan = state.get("turn_plan") or {}
        try:
            turn_mode = TurnMode(turn_plan.get("turn_mode", "chat_turn"))
        except ValueError:
            turn_mode = TurnMode.CHAT
        visual_focus = self._visual_focus_states.get(session_id, VisualFocusState())
        visual_summary = turn_plan.get("reply_context_summary", "") if turn_mode in (TurnMode.SCREEN_GROUNDED, TurnMode.SCREEN_FOLLOWUP) else None
        self._visual_focus_states[session_id] = visual_focus.after_turn(
            turn_id=state["turn_id"], turn_mode=turn_mode, visual_summary=visual_summary,
        )

        # Periodically upgrade episode summary with LLM (every 5 turns)
        self._maybe_generate_llm_summary(session_id)

        return {"emotion_state": emotion_state}

    def _maybe_generate_llm_summary(self, session_id: str) -> None:
        """Replace the concatenated episode summary with an LLM-generated one."""
        try:
            episode = self.memory_repository.episode_repo.get_or_create_active(session_id)
            if episode.turn_count < _LLM_SUMMARY_INTERVAL:
                return
            if episode.turn_count % _LLM_SUMMARY_INTERVAL != 0:
                return

            turns = self.memory_repository._load_episode_turns(episode.id, limit=10)
            if not turns:
                return

            dialogue = "\n".join(
                f"用户：{t['user_text']}\n回复：{t['reply_text']}" for t in turns
            )
            prompt = (
                "请用1-2句中文概括以下对话的主要内容和氛围，不超过80字：\n\n"
                f"{dialogue}\n\n"
                "只输出概括文字，不要解释。"
            )
            summary = self.chat_provider.classify_turn(prompt=prompt).strip()
            if summary and len(summary) < 200:
                self.memory_repository.episode_repo.update_summary(episode.id, summary)
        except Exception as exc:
            _log(f"[WARN] LLM episode summary generation failed (non-fatal): {exc}")

    def _emit_idle(self, state: AgentGraphState) -> AgentGraphState:
        return {
            "ui_state": "idle",
            "emitted_events": _append_event(
                state,
                {
                    "type": "state_updated",
                    "state": "idle",
                    "moodTag": state.get("emotion_state", {}).get("mood_tag", "calm"),
                    "hint": "我会继续在桌面边上陪你。",
                },
            ),
        }

    def _handle_error(self, state: AgentGraphState) -> AgentGraphState:
        emitted_events = state.get("emitted_events", []).copy()
        if state.get("error_provider"):
            emitted_events.append(
                {
                    "type": "settings_needed",
                    "provider": state["error_provider"],
                    "message": state["error"],
                }
            )
        emitted_events.append(
            {
                "type": "error_state",
                "state": "error",
                "message": state.get("error", "发生了未知错误。"),
                "recoverable": state.get("recoverable", True),
            }
        )
        emitted_events.append(
            {
                "type": "state_updated",
                "state": "idle",
                "moodTag": "concerned",
                "hint": "刚刚那一步没接好，我们可以再试一次。",
            }
        )
        return {
            "ui_state": "error",
            "emitted_events": emitted_events,
        }

    def _preprocess_turn_for_decision(self, state: AgentGraphState) -> AgentGraphState:
        context_events = list(state.get("context_events", []))
        audio_input = state.get("audio_input")
        has_explicit_utterance = any(
            event.get("type") in {"user_text", "user_speech_transcript"}
            for event in context_events
        )

        if audio_input and not has_explicit_utterance:
            timestamp = max((int(event.get("timestamp", 0)) for event in context_events), default=0)
            try:
                _audio_bytes = base64.b64decode(audio_input["audio_base64"])
                _mime = audio_input.get("mime_type")
                transcript = self.asr_provider.transcribe(
                    _audio_bytes,
                    mime_type=_mime,
                ).strip()
            except ProviderConfigurationError as exc:
                return {
                    **state,
                    "error": str(exc),
                    "error_provider": exc.provider,
                    "recoverable": True,
                }
            except Exception as exc:
                return {
                    **state,
                    "error": f"语音转写失败：{exc}",
                    "error_provider": "asr",
                    "recoverable": True,
                }

            if not transcript:
                return {
                    **state,
                    "error": "没有听清楚这次语音，可以再说一次吗？",
                    "error_provider": "asr",
                    "recoverable": True,
                }

            context_events.append(
                {
                    "type": "user_speech_transcript",
                    "text": transcript,
                    "origin": "asr",
                    "timestamp": timestamp,
                }
            )
            audio_input = None

        return {
            **state,
            "context_events": context_events,
            "audio_input": audio_input,
            "context_envelope": build_context_envelope(context_events),
        }

    def _organize_turn_pre_graph(self, state: AgentGraphState) -> AgentGraphState:
        session_id = state["session_id"]
        visual_focus = self._visual_focus_states.get(session_id, VisualFocusState())
        memory_snapshot = self.memory_repository.load_snapshot(session_id)
        recent_turns = memory_snapshot.get("recent_turns", [])
        conversation_bridge = build_conversation_bridge(recent_turns)
        visual_bridge = build_visual_bridge(visual_focus)
        envelope = InputEnvelope.from_events(
            state.get("context_events", []),
            existing_visual_summary=visual_focus.last_visual_summary,
        )
        # Skip LLM classify for plain text input without visual context
        # and no screen-related intent keywords
        _user_text = (envelope.latest_text or envelope.latest_speech or "")
        _screen_keywords = ("屏幕", "画面", "截图", "看看", "看一下", "看下", "screen")
        _needs_classify = (
            envelope.has_visual_context
            or visual_focus.visual_focus_active
            or any(kw in _user_text for kw in _screen_keywords)
        )
        if _needs_classify:
            organizer = TurnOrganizer(classifier=self.chat_provider)
            plan = organizer.organize(
                envelope=envelope, visual_focus=visual_focus,
                conversation_bridge=conversation_bridge, visual_bridge=visual_bridge,
            )
        else:
            plan = TurnPlan._fallback()
        return {
            **state,
            "turn_plan": plan.to_dict(),
            "visual_focus": visual_focus.to_dict(),
            "conversation_bridge": conversation_bridge,
            "visual_bridge": visual_bridge,
            "memory_snapshot": memory_snapshot,  # reused in _load_memory to avoid double load
        }

    def _maybe_request_screen_capture(self, state: AgentGraphState) -> list[dict] | None:
        turn_plan = state.get("turn_plan") or {}
        if not turn_plan.get("needs_fresh_capture"):
            return None

        # Already have visual context — no need to capture
        envelope = state.get("context_envelope") or build_context_envelope(state.get("context_events", []))
        if envelope.get("has_visual_context"):
            return None

        # Policy gating
        latest_active_app = envelope.get("latest_active_app") or {}
        whitelist = self.settings.get("screen_capture_whitelist", [])
        if not should_allow_capture(
            capture_kind="implicit",
            foreground_app_name=latest_active_app.get("app_name"),
            whitelist=whitelist if isinstance(whitelist, list) else [],
        ):
            return None

        self.pending_turns[state["turn_id"]] = state
        return [
            {
                "type": "state_updated",
                "state": "thinking",
                "moodTag": "focused",
                "hint": "我先看看你现在的屏幕。",
            },
            {
                "type": "tool_request",
                "turnId": state["turn_id"],
                "toolName": "capture_screen",
                "captureMode": "full",
                "implicit": True,
            },
        ]

    def _apply_tool_result(
        self,
        *,
        pending_state: AgentGraphState,
        payload: dict | None,
        error: str | None,
    ) -> AgentGraphState:
        context_events = list(pending_state.get("context_events", []))
        if payload:
            timestamp = int(payload.get("captured_at") or 0)
            if payload.get("app_name") or payload.get("window_title"):
                context_events.append(
                    {
                        "type": "active_app_context",
                        "app_name": payload.get("app_name"),
                        "window_title": payload.get("window_title"),
                        "timestamp": timestamp,
                    }
                )
            context_events.append(
                {
                    "type": "screen_snapshot",
                    "image_base64": payload["image_base64"],
                    "mime_type": payload["mime_type"],
                    "timestamp": timestamp,
                }
            )

        resumed_state = {
            **pending_state,
            "context_events": context_events,
            "context_envelope": build_context_envelope(context_events),
        }

        # Re-run organizer with updated visual context (spec recapture loop steps 5-6)
        resumed_state = self._organize_turn_pre_graph(resumed_state)
        return resumed_state

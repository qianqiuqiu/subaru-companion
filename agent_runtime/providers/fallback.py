from __future__ import annotations

import hashlib
import math
import re

from .base import ProviderConfigurationError
from ..memory.fact_extractor import NAME_PATTERN, extract_facts_regex


def normalize_preferred_name(value: str) -> str:
    return re.sub(r"(就好|好了|吧|呀|哦)$", "", value).strip()


def pick_affect_tag(text: str) -> str:
    if re.search(r"(累|困|熬夜|休息|早点睡)", text):
        return "caring"
    if re.search(r"(笑|开心|好玩)", text):
        return "playful"
    if re.search(r"(抱歉|对不起|没反应)", text):
        return "apologetic"
    return "warm"


def _find_latest_active_app_context(context_events: list[dict]) -> dict | None:
    for event in reversed(context_events):
        if event.get("type") == "active_app_context":
            return event
    return None


class MissingAsrProvider:
    def transcribe(self, _audio_bytes: bytes, mime_type: str | None = None) -> str:
        raise ProviderConfigurationError("asr", "语音转写需要配置 OPENAI_API_KEY。")


class FallbackChatProvider:
    def generate_reply(
        self,
        *,
        utterance: dict,
        context_events: list[dict],
        character: dict,
        memory_snapshot: dict,
        retrieval_context: list[dict],
        emotion_state: dict,
        **kwargs,
    ) -> dict:
        user_text = utterance["text"]
        extracted_name = None
        name_match = NAME_PATTERN.search(user_text)
        if name_match:
            extracted_name = normalize_preferred_name(name_match.group(1))

        preferred_name = extracted_name or memory_snapshot["user_facts"].get("preferredName")
        affect_tag = pick_affect_tag(user_text)
        address = f"{preferred_name}，" if preferred_name else ""
        recent_sleep_context = "熬夜" in memory_snapshot["summary"] or bool(
            re.search(r"(熬夜|累|困)", user_text)
        )
        active_app_context = _find_latest_active_app_context(context_events)
        has_screen_snapshot = any(event.get("type") == "screen_snapshot" for event in context_events)
        referenced_past = memory_snapshot.get("referenced_past", [])

        first_sentence = "我有认真在听，你不用急着把心情藏起来。"
        if affect_tag == "caring":
            first_sentence = "先把肩膀放松一点，我想陪你把今天慢慢收住。"
        elif affect_tag == "playful":
            first_sentence = "你这样一说，连桌面上的空气都跟着轻快起来了。"
        elif affect_tag == "apologetic":
            first_sentence = "刚刚让你等到了的话，我现在把注意力全拉回来陪你。"

        continuity_sentence = (
            "如果今天真的很累，就让我提醒你早点休息，好吗？"
            if recent_sleep_context
            else "你继续说，我会把重要的小习惯都替你记着。"
        )

        if retrieval_context:
            focus_label = retrieval_context[0]["content"][:24]
            continuity_sentence = f"我刚帮你把相关设定也翻了一下，像是：{focus_label}。"
        elif referenced_past:
            continuity_sentence = f"我翻到之前一段相关内容了，像是：{referenced_past[0].get('summary', '之前那段对话')}。"
        elif has_screen_snapshot:
            focus_label = (
                active_app_context.get("window_title")
                or active_app_context.get("app_name")
                or "你眼前的内容"
            ) if active_app_context else "你眼前的内容"
            continuity_sentence = f"{focus_label} 我也会一起留意着，你只管把重点交给我。"

        reply_text = f"{address}{first_sentence}{continuity_sentence}"
        memory_writes = extract_facts_regex(user_text)

        return {
            "text": reply_text,
            "affect_tag": affect_tag,
            "memory_writes": memory_writes,
            "debug_meta": {
                "engine": "fallback-template",
                "mood": emotion_state.get("mood_tag", "calm"),
            },
        }


    def classify_turn(self, *, prompt: str) -> str:
        return ""

    def analyze_screen(self, *, prompt: str, image_base64: str, mime_type: str) -> str:
        return ""


class FallbackEmbeddingProvider:
    """Lightweight n-gram TF-IDF embedding — no model, no network, no GPU.

    Produces sparse-style vectors by hashing character bigrams into fixed
    dimensions.  Much better than pure SHA256 hashing because overlapping
    text (e.g. "咖啡" vs "喝咖啡") shares bigrams and therefore has non-zero
    cosine similarity.
    """

    def __init__(self, dimensions: int = 64) -> None:
        self.dimensions = dimensions

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        if not text:
            return vector

        # Extract character bigrams + individual CJK characters as features
        features: list[str] = []
        chars = list(text.lower())
        for i in range(len(chars) - 1):
            features.append(chars[i] + chars[i + 1])  # bigram
        for c in chars:
            if "\u4e00" <= c <= "\u9fff":
                features.append(c)  # individual CJK char

        if not features:
            # Fallback for very short or non-CJK text
            for token in re.split(r"\s+", text.lower()):
                if token:
                    features.append(token)

        if not features:
            return vector

        # Hash each feature into the vector (additive, like a counting Bloom filter)
        for feature in features:
            digest = hashlib.sha256(feature.encode("utf-8")).digest()
            # Use two hash positions per feature for better distribution
            idx1 = digest[0] % self.dimensions
            idx2 = digest[1] % self.dimensions
            sign = 1.0 if digest[2] < 128 else -1.0
            vector[idx1] += sign
            vector[idx2] += sign * 0.5

        # L2 normalize
        magnitude = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / magnitude for v in vector]

from __future__ import annotations

from datetime import datetime

from anthropic import AnthropicBedrock

from ..memory.fact_extractor import (
    build_memory_extraction_instruction,
    extract_facts_regex,
    merge_memory_writes,
    strip_memory_block,
)
from .base import ProviderConfigurationError
from .fallback import pick_affect_tag


# With 200K context we can afford generous limits.
# This is the max number of *past* turns injected from memory.
# The sliding window always keeps the most recent N turns.
MAX_CONVERSATION_TURNS = 20
MAX_OUTPUT_TOKENS = 400

BEDROCK_MODEL = "us.anthropic.claude-haiku-4-5-20251001-v1:0"


def _build_system_prompt(
    *,
    character: dict,
    memory_snapshot: dict,
    retrieval_context: list[dict],
    emotion_state: dict,
    app_context: dict | None = None,
) -> str:
    facets = character.get("personality_facets", {})
    scene_hints = character.get("scene_hints", {})

    sections: list[str] = [
        f"你是{character['display_name']}。以下是你的人格，请自然内化。",
        f"【你是谁】\n{character['persona_core']}",
    ]

    # Personality
    personality_lines = [f"气质：{facets.get('temperament', '')}"]
    if facets.get("speech_habits"):
        personality_lines.append("说话习惯：\n" + "\n".join(f"- {h}" for h in facets["speech_habits"]))
    if facets.get("quirks"):
        personality_lines.append("小特点：\n" + "\n".join(f"- {q}" for q in facets["quirks"]))
    if facets.get("boundaries"):
        personality_lines.append("边界：\n" + "\n".join(f"- {b}" for b in facets["boundaries"]))
    sections.append("【性格】\n" + "\n".join(personality_lines))

    guardrails = character.get("role_guardrails", [])
    if guardrails:
        sections.append("【绝对不能做的事】\n" + "\n".join(f"- {g}" for g in guardrails))

    # Scene
    now = datetime.now()
    hour_now = now.hour
    time_hints = scene_hints.get("time_of_day", {})
    time_hint = None
    for _period, config in time_hints.items():
        if hour_now in config.get("hours", []):
            time_hint = config.get("hint", "")
            break
    scene_lines: list[str] = [f"当前时间：{now.strftime('%Y年%m月%d日 %H:%M')}"]
    if time_hint:
        scene_lines.append(time_hint)
    if app_context and app_context.get("app_name"):
        app_name = app_context["app_name"]
        app_hints = scene_hints.get("app_context", {})
        app_hint = None
        for _category, cfg in app_hints.items():
            if any(kw in app_name.lower() for kw in cfg.get("keywords", [])):
                app_hint = cfg.get("hint", "")
                break
        if app_hint:
            scene_lines.append(f"用户正在使用：{app_name} — {app_hint}")
    if scene_lines:
        sections.append("【当前场景】\n" + "\n".join(scene_lines))

    # Memory — facts only, conversation history is in the messages array
    facts = memory_snapshot.get("user_facts", {})
    if facts:
        fact_items = ", ".join(f"{k}={v}" for k, v in facts.items())
        memory_parts = [f"你记得的事：{fact_items}"]
    else:
        memory_parts = []
    persona_traits = memory_snapshot.get("persona_traits", {})
    if persona_traits:
        trait_parts = []
        for category, entries in persona_traits.items():
            if isinstance(entries, dict):
                for k, v in entries.items():
                    trait_parts.append(f"{k}={v}")
        if trait_parts:
            memory_parts.append(f"长期了解：{', '.join(trait_parts)}")
    if memory_parts:
        sections.append("【你记得的事】\n" + "\n".join(memory_parts))

    lore = "\n".join(
        f"- {item['content']}" for item in retrieval_context[:4] if item.get("content")
    )
    if lore:
        sections.append(f"【补充参考】\n{lore}")

    sections.append(f"【当前情绪】\n{emotion_state.get('mood_tag', 'calm')}")

    style_items = character.get("style_guide", [])
    if style_items:
        sections.append("【回复风格】\n" + "\n".join(f"- {s}" for s in style_items))

    sections.append(f"【记忆提取】\n{build_memory_extraction_instruction()}")

    proactive_addendum = character.get("proactive_addendum")
    if proactive_addendum:
        sections.append(f"【主动搭话指引】\n{proactive_addendum}")

    return "\n\n".join(sections)


def _build_messages(
    *,
    utterance: dict,
    context_events: list[dict],
    memory_snapshot: dict,
) -> list[dict]:
    """Build a real multi-turn conversation from memory + current turn.

    Uses a sliding window: always the most recent MAX_CONVERSATION_TURNS turns
    from memory, so turn 21 still remembers turns 2-21.
    """
    messages: list[dict] = []

    # Inject recent conversation turns as actual user/assistant message pairs
    recent_turns = memory_snapshot.get("recent_turns", [])
    for turn in recent_turns[-MAX_CONVERSATION_TURNS:]:
        messages.append({"role": "user", "content": turn["user_text"]})
        messages.append({"role": "assistant", "content": turn["reply_text"]})

    # Current turn: build multimodal user message
    content: list[dict] = []

    # Add images from context_events
    for event in context_events:
        if event.get("type") == "screen_snapshot":
            mime = event.get("mime_type", "image/jpeg")
            content.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": mime,
                    "data": event["image_base64"],
                },
            })

    # Add active app context as text
    for event in reversed(context_events):
        if event.get("type") == "active_app_context":
            app_info_parts = []
            if event.get("app_name"):
                app_info_parts.append(f"前台应用：{event['app_name']}")
            if event.get("window_title"):
                app_info_parts.append(f"窗口标题：{event['window_title']}")
            if app_info_parts:
                content.append({"type": "text", "text": "\n".join(app_info_parts)})
            break

    # User's actual text
    content.append({"type": "text", "text": utterance["text"]})

    messages.append({"role": "user", "content": content})
    return messages


class AnthropicChatProvider:
    def __init__(
        self,
        *,
        aws_access_key: str = "",
        aws_secret_key: str = "",
        aws_region: str = "us-east-1",
        model: str = BEDROCK_MODEL,
    ) -> None:
        if not aws_access_key or not aws_secret_key:
            raise ProviderConfigurationError(
                "persona",
                "AWS Bedrock 需要配置 Access Key 和 Secret Key。"
                "请在设置页面的 AWS Bedrock 卡片中填写凭证。",
            )
        self.client = AnthropicBedrock(
            aws_access_key=aws_access_key,
            aws_secret_key=aws_secret_key,
            aws_region=aws_region,
        )
        self.model = model

    def generate_reply(
        self,
        *,
        utterance: dict,
        context_events: list[dict],
        character: dict,
        memory_snapshot: dict,
        retrieval_context: list[dict],
        emotion_state: dict,
        turn_plan: dict | None = None,
        visual_analysis: dict | None = None,
        input_arbitration: dict | None = None,
    ) -> dict:
        app_context = _extract_app_context(context_events)

        system = _build_system_prompt(
            character=character,
            memory_snapshot=memory_snapshot,
            retrieval_context=retrieval_context,
            emotion_state=emotion_state,
            app_context=app_context,
        )
        messages = _build_messages(
            utterance=utterance,
            context_events=context_events,
            memory_snapshot=memory_snapshot,
        )

        response = self.client.messages.create(
            model=self.model,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=system,
            messages=messages,
        )

        reply_text = ""
        for block in response.content:
            if block.type == "text":
                reply_text += block.text
        reply_text = reply_text.strip()

        if not reply_text:
            raise RuntimeError("角色生成失败：模型没有返回可播报的文本。")

        reply_text, llm_memory = strip_memory_block(reply_text)
        regex_memory = extract_facts_regex(utterance["text"])
        memory_writes = merge_memory_writes(llm_memory, regex_memory)

        return {
            "text": reply_text,
            "affect_tag": pick_affect_tag(utterance["text"]),
            "memory_writes": memory_writes,
            "debug_meta": {"engine": "anthropic-bedrock"},
        }

    def stream_reply(
        self,
        *,
        utterance: dict,
        context_events: list[dict],
        character: dict,
        memory_snapshot: dict,
        retrieval_context: list[dict],
        emotion_state: dict,
        turn_plan: dict | None = None,
        visual_analysis: dict | None = None,
        input_arbitration: dict | None = None,
    ):
        app_context = _extract_app_context(context_events)

        system = _build_system_prompt(
            character=character,
            memory_snapshot=memory_snapshot,
            retrieval_context=retrieval_context,
            emotion_state=emotion_state,
            app_context=app_context,
        )
        messages = _build_messages(
            utterance=utterance,
            context_events=context_events,
            memory_snapshot=memory_snapshot,
        )

        with self.client.messages.stream(
            model=self.model,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=system,
            messages=messages,
        ) as stream:
            full_text = ""
            for text in stream.text_stream:
                full_text += text
                yield {"type": "text_delta", "delta": text}

        reply_text = full_text.strip()
        if not reply_text:
            raise RuntimeError("角色生成失败：模型没有返回可播报的文本。")

        reply_text, llm_memory = strip_memory_block(reply_text)
        regex_memory = extract_facts_regex(utterance["text"])
        memory_writes = merge_memory_writes(llm_memory, regex_memory)

        yield {
            "type": "completed",
            "reply": {
                "text": reply_text,
                "affect_tag": pick_affect_tag(utterance["text"]),
                "memory_writes": memory_writes,
                "debug_meta": {"engine": "anthropic-bedrock-stream"},
            },
        }

    def classify_turn(self, *, prompt: str) -> str:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=400,
            messages=[{"role": "user", "content": prompt}],
        )
        for block in response.content:
            if block.type == "text":
                return block.text.strip()
        return ""

    def analyze_screen(self, *, prompt: str, image_base64: str, mime_type: str) -> str:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=500,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": mime_type,
                            "data": image_base64,
                        },
                    },
                    {"type": "text", "text": prompt},
                ],
            }],
        )
        for block in response.content:
            if block.type == "text":
                return block.text.strip()
        return ""


def _extract_app_context(context_events: list[dict]) -> dict | None:
    for event in reversed(context_events):
        if event.get("type") == "active_app_context":
            return {
                "app_name": event.get("app_name", ""),
                "window_title": event.get("window_title", ""),
            }
    return None


__all__ = ["AnthropicChatProvider"]

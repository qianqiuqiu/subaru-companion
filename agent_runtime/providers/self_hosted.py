from __future__ import annotations

import json
import urllib.error
import urllib.request as urllib_request

from .base import ProviderConfigurationError
from ..memory.fact_extractor import extract_facts_regex, merge_memory_writes, strip_memory_block
from .openai import _build_developer_prompt, _build_user_content, pick_affect_tag


def _convert_user_content_for_chat_completions(content: list[dict]) -> list[dict]:
    chat_content: list[dict] = []
    for item in content:
        if item.get("type") == "input_text":
            chat_content.append({"type": "text", "text": item["text"]})
        elif item.get("type") == "input_image":
            chat_content.append(
                {
                    "type": "image_url",
                    "image_url": {
                        "url": item["image_url"],
                        "detail": item.get("detail", "low"),
                    },
                }
            )
    return chat_content


def _extract_message_text(response_payload: dict) -> str:
    choices = response_payload.get("choices") or []
    if not choices:
        return ""

    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, str):
        return content.strip()

    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            elif isinstance(item, str):
                parts.append(item)
        return "".join(parts).strip()

    if content is None:
        return ""

    return str(content).strip()


class SelfHostedChatProvider:
    def __init__(
        self,
        *,
        base_url: str,
        model: str = "qwen3-vl-8b-instruct",
        api_key: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = base_url.strip().rstrip("/")
        self.model = model.strip()
        self.api_key = api_key.strip() if api_key else ""
        self.timeout = timeout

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
        response_text = self._chat_completion(
            messages=[
                {
                    "role": "system",
                    "content": _build_developer_prompt(
                        utterance=utterance,
                        character=character,
                        memory_snapshot=memory_snapshot,
                        retrieval_context=retrieval_context,
                        emotion_state=emotion_state,
                        turn_plan=turn_plan,
                        visual_analysis=visual_analysis,
                        input_arbitration=input_arbitration,
                    ),
                },
                {
                    "role": "user",
                    "content": _convert_user_content_for_chat_completions(
                        _build_user_content(utterance=utterance, context_events=context_events)
                    ),
                },
            ],
            max_tokens=380,
        )

        if not response_text:
            raise RuntimeError("角色生成失败：模型没有返回可播报的文本。")

        response_text, llm_memory = strip_memory_block(response_text)
        regex_memory = extract_facts_regex(utterance["text"])
        memory_writes = merge_memory_writes(llm_memory, regex_memory)

        return {
            "text": response_text,
            "affect_tag": pick_affect_tag(utterance["text"]),
            "memory_writes": memory_writes,
            "debug_meta": {"engine": "self-hosted-chat-completions"},
        }

    def classify_turn(self, *, prompt: str) -> str:
        return self._chat_completion(
            messages=[{"role": "system", "content": prompt}],
            max_tokens=400,
        )

    def analyze_screen(self, *, prompt: str, image_base64: str, mime_type: str) -> str:
        return self._chat_completion(
            messages=[
                {"role": "system", "content": prompt},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{mime_type};base64,{image_base64}",
                                "detail": "low",
                            },
                        }
                    ],
                },
            ],
            max_tokens=500,
        )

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
        messages = [
            {
                "role": "system",
                "content": _build_developer_prompt(
                    utterance=utterance,
                    character=character,
                    memory_snapshot=memory_snapshot,
                    retrieval_context=retrieval_context,
                    emotion_state=emotion_state,
                    turn_plan=turn_plan,
                    visual_analysis=visual_analysis,
                    input_arbitration=input_arbitration,
                ),
            },
            {
                "role": "user",
                "content": _convert_user_content_for_chat_completions(
                    _build_user_content(utterance=utterance, context_events=context_events)
                ),
            },
        ]

        full_text = ""
        for chunk_text in self._chat_completion_stream(messages=messages, max_tokens=380):
            full_text += chunk_text
            yield {"type": "text_delta", "delta": chunk_text}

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
                "debug_meta": {"engine": "self-hosted-chat-completions-stream"},
            },
        }

    def _chat_completion_stream(self, *, messages: list[dict], max_tokens: int):
        """Yield text deltas from a streaming chat completion request."""
        if not self.base_url:
            raise ProviderConfigurationError("persona", "自托管推理需要配置 base_url。")
        if not self.model:
            raise ProviderConfigurationError("persona", "自托管推理需要配置 model。")

        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "stream": True,
        }
        request = urllib_request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
            },
            method="POST",
        )
        if self.api_key:
            request.add_header("Authorization", f"Bearer {self.api_key}")

        opener = urllib_request.build_opener(urllib_request.ProxyHandler({}))
        try:
            response = opener.open(request, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            error_body = ""
            try:
                error_body = exc.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            detail = error_body or getattr(exc, "reason", "") or str(exc)
            raise RuntimeError(f"自托管推理请求失败：{detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"自托管推理服务连接失败：{exc.reason}") from exc

        try:
            for raw_line in response:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or line.startswith(":"):
                    continue
                if not line.startswith("data:"):
                    continue
                data = line[len("data:"):].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    continue
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                content = delta.get("content")
                if content:
                    yield content
        finally:
            response.close()

    def _chat_completion(self, *, messages: list[dict], max_tokens: int) -> str:
        if not self.base_url:
            raise ProviderConfigurationError("persona", "自托管推理需要配置 base_url。")
        if not self.model:
            raise ProviderConfigurationError("persona", "自托管推理需要配置 model。")

        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
        }
        request = urllib_request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        if self.api_key:
            request.add_header("Authorization", f"Bearer {self.api_key}")

        # Use a proxy-free opener so localhost requests are not routed through
        # any system HTTP proxy that may be configured.
        opener = urllib_request.build_opener(urllib_request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=self.timeout) as response:
                raw_response = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            error_body = ""
            try:
                error_body = exc.read().decode("utf-8", errors="replace")
            except Exception:
                error_body = ""
            detail = error_body or getattr(exc, "reason", "") or str(exc)
            raise RuntimeError(f"自托管推理请求失败：{detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"自托管推理服务连接失败：{exc.reason}") from exc

        try:
            response_payload = json.loads(raw_response)
        except json.JSONDecodeError as exc:
            raise RuntimeError("自托管推理服务返回了无效的 JSON。") from exc

        return _extract_message_text(response_payload)


__all__ = ["SelfHostedChatProvider"]

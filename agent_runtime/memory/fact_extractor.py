"""Centralised fact extraction from LLM replies and user utterances.

Provides helpers consumed by every chat provider so that memory-write
logic is defined once rather than duplicated across openai / anthropic /
self-hosted / fallback providers.
"""
from __future__ import annotations

import json
import re

# ---------------------------------------------------------------------------
# Regex patterns (migrated from providers/fallback.py)
# ---------------------------------------------------------------------------

NAME_PATTERN = re.compile(r"(?:叫我|喊我|称呼我)([^\s，。！？!?,]{1,8})")

_FATIGUE_RE = re.compile(r"(熬夜|累|困|休息|好累|太累|没睡)")
_MOOD_NEGATIVE_RE = re.compile(r"(急死|烦死|气死|难受|郁闷|焦虑|压力大|崩溃|emo)")
_MOOD_POSITIVE_RE = re.compile(r"(开心|高兴|太好了|太棒了|好开心|兴奋)")

# ---------------------------------------------------------------------------
# Memory block parsing
# ---------------------------------------------------------------------------

_MEMORY_BLOCK_RE = re.compile(r"<memory>\s*(.*?)\s*</memory>[\s\S]{0,20}$", re.DOTALL)
_MEMORY_PARTIAL_RE = re.compile(r"<memory>[\s\S]*$")


def strip_memory_block(text: str) -> tuple[str, dict]:
    """Strip ``<memory>…</memory>`` from the end of *text*.

    Returns ``(cleaned_text, memory_writes)`` where *memory_writes* is
    ``{"user_facts": {…}}`` on success, or ``{}`` on parse failure / absence.
    """
    # Try complete block first
    match = _MEMORY_BLOCK_RE.search(text)
    if match:
        json_text = match.group(1).strip()
        cleaned = text[: match.start()].rstrip()
        try:
            data = json.loads(json_text)
            facts = data.get("facts", {})
            if isinstance(facts, dict):
                return cleaned, {"user_facts": facts}
            return cleaned, {}
        except (json.JSONDecodeError, TypeError):
            return cleaned, {}

    # Partial / unterminated block (streaming edge-case)
    partial = _MEMORY_PARTIAL_RE.search(text)
    if partial:
        cleaned = text[: partial.start()].rstrip()
        return cleaned, {}

    return text, {}


# ---------------------------------------------------------------------------
# Regex-based fallback extraction (original behaviour)
# ---------------------------------------------------------------------------

def _normalize_preferred_name(value: str) -> str:
    return re.sub(r"(就好|好了|吧|呀|哦)$", "", value).strip()


def extract_facts_regex(user_text: str) -> dict:
    """Extract user facts from *user_text* using hardcoded patterns.

    This is the legacy extraction that serves as a fallback when the LLM
    does not produce a ``<memory>`` block.
    """
    memory_writes: dict = {}

    name_match = NAME_PATTERN.search(user_text)
    if name_match:
        memory_writes.setdefault("user_facts", {})["preferredName"] = (
            _normalize_preferred_name(name_match.group(1))
        )

    if _FATIGUE_RE.search(user_text):
        memory_writes["summary_note"] = "用户近期状态偏疲惫，需要温柔提醒休息。"

    if _MOOD_NEGATIVE_RE.search(user_text):
        memory_writes.setdefault("user_facts", {})["mood"] = "负面情绪"

    if _MOOD_POSITIVE_RE.search(user_text):
        memory_writes.setdefault("user_facts", {})["mood"] = "积极情绪"

    return memory_writes


# ---------------------------------------------------------------------------
# Merge helpers
# ---------------------------------------------------------------------------

def merge_memory_writes(llm_writes: dict, regex_writes: dict) -> dict:
    """Merge LLM-extracted facts with regex-extracted facts.

    LLM facts take priority; regex facts fill gaps.
    """
    llm_facts = llm_writes.get("user_facts", {})
    regex_facts = regex_writes.get("user_facts", {})

    merged_facts = {**regex_facts, **llm_facts}  # llm overwrites regex

    result: dict = {}
    if merged_facts:
        result["user_facts"] = merged_facts

    # Preserve summary_note from regex if present
    if "summary_note" in regex_writes:
        result["summary_note"] = regex_writes["summary_note"]

    return result


# ---------------------------------------------------------------------------
# Prompt instruction
# ---------------------------------------------------------------------------

def build_memory_extraction_instruction() -> str:
    """Return the Chinese instruction appended to the system prompt."""
    return (
        "如果这轮对话中你了解到了关于用户的新信息"
        "（比如名字、职业、爱好、习惯、近况、日程、偏好等），"
        "请在回复最末尾附加：\n"
        "<memory>{\"facts\": {\"key\": \"value\", ...}}</memory>\n"
        "key 用简短英文标签（如 preferredName, job, hobby, mood, recentEvent, "
        "schedule, pet, drink, school），value 用中文。\n"
        "如果没有新信息则不要输出 <memory> 标记。\n"
        "这个标记会被系统自动移除，用户不会看到。"
    )

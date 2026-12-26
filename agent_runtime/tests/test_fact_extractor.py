"""Tests for agent_runtime.memory.fact_extractor."""
from agent_runtime.memory.fact_extractor import (
    build_memory_extraction_instruction,
    extract_facts_regex,
    merge_memory_writes,
    strip_memory_block,
)


# ---------------------------------------------------------------------------
# strip_memory_block
# ---------------------------------------------------------------------------

def test_strip_memory_block_extracts_valid_json():
    text = '好的呀，我记住了！<memory>{"facts": {"job": "程序员", "hobby": "弹吉他"}}</memory>'
    cleaned, writes = strip_memory_block(text)
    assert cleaned == "好的呀，我记住了！"
    assert writes == {"user_facts": {"job": "程序员", "hobby": "弹吉他"}}


def test_strip_memory_block_no_tag():
    text = "今天天气真不错呢"
    cleaned, writes = strip_memory_block(text)
    assert cleaned == text
    assert writes == {}


def test_strip_memory_block_malformed_json():
    text = "你好<memory>not valid json</memory>"
    cleaned, writes = strip_memory_block(text)
    assert cleaned == "你好"
    assert writes == {}


def test_strip_memory_block_partial_tag():
    """Streaming edge case: incomplete <memory> block."""
    text = '一些对话内容<memory>{"facts": {"key": "val'
    cleaned, writes = strip_memory_block(text)
    assert cleaned == "一些对话内容"
    assert writes == {}


def test_strip_memory_block_with_whitespace_around_json():
    text = '回复文字\n<memory>\n  {"facts": {"pet": "猫"}}\n</memory>\n'
    cleaned, writes = strip_memory_block(text)
    assert cleaned == "回复文字"
    assert writes == {"user_facts": {"pet": "猫"}}


def test_strip_memory_block_empty_facts():
    text = '回复<memory>{"facts": {}}</memory>'
    cleaned, writes = strip_memory_block(text)
    assert cleaned == "回复"
    assert writes == {"user_facts": {}}


# ---------------------------------------------------------------------------
# extract_facts_regex
# ---------------------------------------------------------------------------

def test_extract_facts_regex_name():
    result = extract_facts_regex("你可以叫我小明吧")
    assert result["user_facts"]["preferredName"] == "小明"


def test_extract_facts_regex_fatigue():
    result = extract_facts_regex("最近真的好累啊")
    assert "summary_note" in result
    assert "疲惫" in result["summary_note"]


def test_extract_facts_regex_no_match():
    result = extract_facts_regex("你好呀")
    assert result == {}


def test_extract_facts_regex_negative_mood():
    result = extract_facts_regex("我要急死了，怎么还不下班")
    assert result["user_facts"]["mood"] == "负面情绪"


def test_extract_facts_regex_positive_mood():
    result = extract_facts_regex("太好了！终于搞定了")
    assert result["user_facts"]["mood"] == "积极情绪"


def test_extract_facts_regex_name_and_fatigue():
    result = extract_facts_regex("叫我阿宝，最近有点困")
    assert result["user_facts"]["preferredName"] == "阿宝"
    assert "summary_note" in result


# ---------------------------------------------------------------------------
# merge_memory_writes
# ---------------------------------------------------------------------------

def test_merge_llm_priority():
    llm = {"user_facts": {"job": "设计师"}}
    regex = {"user_facts": {"job": "程序员", "preferredName": "小明"}}
    merged = merge_memory_writes(llm, regex)
    assert merged["user_facts"]["job"] == "设计师"  # LLM wins
    assert merged["user_facts"]["preferredName"] == "小明"  # regex preserved


def test_merge_preserves_regex_only():
    llm = {}
    regex = {"user_facts": {"preferredName": "小红"}, "summary_note": "疲惫"}
    merged = merge_memory_writes(llm, regex)
    assert merged["user_facts"]["preferredName"] == "小红"
    assert merged["summary_note"] == "疲惫"


def test_merge_both_empty():
    merged = merge_memory_writes({}, {})
    assert merged == {}


def test_merge_llm_only():
    llm = {"user_facts": {"drink": "拿铁"}}
    merged = merge_memory_writes(llm, {})
    assert merged["user_facts"]["drink"] == "拿铁"


# ---------------------------------------------------------------------------
# build_memory_extraction_instruction
# ---------------------------------------------------------------------------

def test_instruction_is_nonempty_and_mentions_memory_tag():
    instruction = build_memory_extraction_instruction()
    assert len(instruction) > 50
    assert "<memory>" in instruction
    assert "facts" in instruction

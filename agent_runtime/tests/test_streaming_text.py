from agent_runtime.streaming_text import NaturalPauseSegmenter


def test_segmenter_flushes_on_strong_and_soft_punctuation():
    segmenter = NaturalPauseSegmenter(min_soft_pause_chars=4, max_buffer_chars=12)

    assert segmenter.push("晚上好，今天") == ["晚上好，"]
    assert segmenter.push("也辛苦了。") == ["今天也辛苦了。"]
    assert segmenter.finish() == []


def test_segmenter_flushes_at_safe_length_when_no_strong_pause_exists():
    segmenter = NaturalPauseSegmenter(min_soft_pause_chars=4, max_buffer_chars=8)

    emitted = segmenter.push("我们慢慢来不用着急")

    assert emitted == ["我们慢慢来不用着"]
    assert segmenter.finish() == ["急"]

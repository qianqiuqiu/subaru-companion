from agent_runtime.context.envelope import InputEnvelope


def test_builds_envelope_from_mixed_events():
    envelope = InputEnvelope.from_events([
        {"type": "user_text", "text": "你看看这个", "timestamp": 100},
        {"type": "screen_snapshot", "image_base64": "img", "mime_type": "image/png", "timestamp": 120},
        {"type": "active_app_context", "app_name": "Code", "window_title": "main.py", "timestamp": 110},
    ])
    assert envelope.latest_text == "你看看这个"
    assert envelope.latest_speech is None
    assert envelope.latest_active_app["app_name"] == "Code"
    assert envelope.latest_screen_snapshot["image_base64"] == "img"
    assert envelope.has_visual_context is True
    assert len(envelope.sorted_events) == 3
    assert envelope.sorted_events[0]["type"] == "user_text"


def test_envelope_keeps_latest_per_type():
    envelope = InputEnvelope.from_events([
        {"type": "user_text", "text": "old", "timestamp": 50},
        {"type": "user_text", "text": "new", "timestamp": 150},
    ])
    assert envelope.latest_text == "new"
    assert len(envelope.trimmed_events) == 1


def test_envelope_with_no_events():
    envelope = InputEnvelope.from_events([])
    assert envelope.latest_text is None
    assert envelope.has_visual_context is False


def test_envelope_exposes_existing_visual_summary():
    envelope = InputEnvelope.from_events(
        [{"type": "user_text", "text": "那这个呢", "timestamp": 200}],
        existing_visual_summary="上一轮看了 VS Code 的报错信息",
    )
    assert envelope.existing_visual_summary == "上一轮看了 VS Code 的报错信息"

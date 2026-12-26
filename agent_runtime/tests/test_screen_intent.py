from agent_runtime.context.aggregator import build_context_envelope
from agent_runtime.context.policy import should_allow_capture
from agent_runtime.context.screen_intent import decide_screen_intent


def test_requests_implicit_capture_for_screen_looking_prompt():
    envelope = build_context_envelope(
        [
            {
                "type": "user_speech_transcript",
                "text": "你看看我现在这个屏幕",
                "origin": "renderer",
                "timestamp": 100,
            }
        ]
    )

    decision = decide_screen_intent(envelope)

    assert decision["needs_implicit_capture"] is True
    assert decision["reason"] == "screen_reference"


def test_does_not_request_capture_for_plain_chat():
    envelope = build_context_envelope(
        [
            {
                "type": "user_text",
                "text": "今天有点困，你陪我聊聊天吧",
                "timestamp": 100,
            }
        ]
    )

    decision = decide_screen_intent(envelope)

    assert decision["needs_implicit_capture"] is False
    assert decision["reason"] == "no_visual_request"


def test_manual_screenshot_suppresses_duplicate_implicit_capture():
    envelope = build_context_envelope(
        [
            {
                "type": "user_speech_transcript",
                "text": "你看看我现在这个屏幕",
                "origin": "renderer",
                "timestamp": 100,
            },
            {
                "type": "screen_snapshot",
                "image_base64": "already-captured",
                "mime_type": "image/png",
                "timestamp": 120,
            },
        ]
    )

    decision = decide_screen_intent(envelope)

    assert decision["needs_implicit_capture"] is False
    assert decision["reason"] == "visual_context_already_present"


def test_whitelist_blocks_implicit_capture_but_not_manual_capture():
    whitelist = ["Code", "Chrome"]

    assert should_allow_capture(
        capture_kind="manual",
        foreground_app_name="BankApp",
        whitelist=whitelist,
    ) is True
    assert should_allow_capture(
        capture_kind="implicit",
        foreground_app_name="BankApp",
        whitelist=whitelist,
    ) is False

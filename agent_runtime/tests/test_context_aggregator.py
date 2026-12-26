from agent_runtime.context.aggregator import build_context_envelope


def test_prefers_later_explicit_expression_as_primary_utterance():
    envelope = build_context_envelope(
        [
            {
                "type": "user_text",
                "text": "先看我打的字",
                "timestamp": 100,
            },
            {
                "type": "user_speech_transcript",
                "text": "其实我后面又说了一句",
                "origin": "renderer",
                "timestamp": 220,
            },
        ]
    )

    assert envelope["primary_utterance"] == {
        "source": "voice",
        "text": "其实我后面又说了一句",
        "timestamp": 220,
    }
    assert envelope["secondary_utterance"] == {
        "source": "text",
        "text": "先看我打的字",
        "timestamp": 100,
    }


def test_trims_to_latest_events_per_context_kind():
    envelope = build_context_envelope(
        [
            {
                "type": "user_text",
                "text": "旧文字",
                "timestamp": 50,
            },
            {
                "type": "user_text",
                "text": "新文字",
                "timestamp": 150,
            },
            {
                "type": "user_speech_transcript",
                "text": "旧语音",
                "origin": "renderer",
                "timestamp": 80,
            },
            {
                "type": "user_speech_transcript",
                "text": "新语音",
                "origin": "asr",
                "timestamp": 180,
            },
            {
                "type": "active_app_context",
                "app_name": "OldApp",
                "window_title": "Old Window",
                "timestamp": 90,
            },
            {
                "type": "active_app_context",
                "app_name": "NewApp",
                "window_title": "New Window",
                "timestamp": 210,
            },
            {
                "type": "screen_snapshot",
                "image_base64": "old-image",
                "mime_type": "image/png",
                "timestamp": 110,
            },
            {
                "type": "screen_snapshot",
                "image_base64": "new-image",
                "mime_type": "image/png",
                "timestamp": 230,
            },
        ]
    )

    assert [event["type"] for event in envelope["trimmed_events"]] == [
        "user_text",
        "user_speech_transcript",
        "active_app_context",
        "screen_snapshot",
    ]
    assert envelope["latest_active_app"] == {
        "type": "active_app_context",
        "app_name": "NewApp",
        "window_title": "New Window",
        "timestamp": 210,
    }
    assert envelope["latest_screen_snapshot"] == {
        "type": "screen_snapshot",
        "image_base64": "new-image",
        "mime_type": "image/png",
        "timestamp": 230,
    }


def test_synthesizes_companion_task_for_screen_only_turn():
    envelope = build_context_envelope(
        [
            {
                "type": "active_app_context",
                "app_name": "Code",
                "window_title": "main.py",
                "timestamp": 100,
            },
            {
                "type": "screen_snapshot",
                "image_base64": "screen-image",
                "mime_type": "image/png",
                "timestamp": 120,
            },
        ]
    )

    assert envelope["primary_utterance"]["source"] == "screen"
    assert "屏幕" in envelope["primary_utterance"]["text"]
    assert envelope["has_visual_context"] is True

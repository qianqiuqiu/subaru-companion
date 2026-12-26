from agent_runtime.protocol import AgentRuntimeServer


class FakeApp:
    def __init__(self) -> None:
        self.received_messages: list[dict] = []

    def handle_message(self, message: dict) -> list[dict]:
        self.received_messages.append(message)
        return [{"type": "health_status", "healthy": True}]


def test_server_parses_input_line_and_serializes_output():
    app = FakeApp()
    server = AgentRuntimeServer(app=app)

    output_lines = list(
        server.handle_input_lines(
            ['{"type":"health_check","requestId":"req-1"}\n']
        )
    )

    assert app.received_messages == [{"type": "health_check", "requestId": "req-1"}]
    assert output_lines == ['{"type":"health_status","healthy":true}\n']


def test_server_serializes_tool_request_output():
    class ToolApp(FakeApp):
        def handle_message(self, message: dict) -> list[dict]:
            self.received_messages.append(message)
            return [
                {
                    "type": "tool_request",
                    "turnId": "turn-9",
                    "toolName": "capture_screen",
                    "captureMode": "full",
                    "implicit": True,
                }
            ]

    app = ToolApp()
    server = AgentRuntimeServer(app=app)

    output_lines = list(
        server.handle_input_lines(
            ['{"type":"health_check","requestId":"req-2"}\n']
        )
    )

    assert app.received_messages == [{"type": "health_check", "requestId": "req-2"}]
    assert output_lines == [
        '{"type":"tool_request","turnId":"turn-9","toolName":"capture_screen","captureMode":"full","implicit":true}\n'
    ]

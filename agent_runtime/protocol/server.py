from __future__ import annotations

import json

from .models import serialize_output_message


class AgentRuntimeServer:
    def __init__(self, app) -> None:
        self.app = app

    def handle_input_lines(self, lines):
        for raw_line in lines:
            line = raw_line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
                events = self.app.handle_message(message)
            except Exception as exc:  # pragma: no cover - exercised through integration flows.
                events = [
                    {
                        "type": "error_state",
                        "state": "error",
                        "message": str(exc),
                        "recoverable": True,
                    }
                ]

            try:
                for event in events:
                    yield f"{serialize_output_message(event)}\n"
            except Exception as exc:
                yield f'{serialize_output_message({"type": "error_state", "state": "error", "message": str(exc), "recoverable": True})}\n'
                yield f'{serialize_output_message({"type": "state_updated", "state": "idle", "moodTag": "calm"})}\n'

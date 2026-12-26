from __future__ import annotations


class NaturalPauseSegmenter:
    def __init__(self, *, min_soft_pause_chars: int = 10, max_buffer_chars: int = 50) -> None:
        self.min_soft_pause_chars = min_soft_pause_chars
        self.max_buffer_chars = max_buffer_chars
        self.buffer = ""

    def push(self, delta: str) -> list[str]:
        if not delta:
            return []

        self.buffer += delta
        emitted: list[str] = []

        while self.buffer:
            flush_index = self._find_flush_index()
            if flush_index is None:
                break
            emitted.append(self.buffer[:flush_index])
            self.buffer = self.buffer[flush_index:]

        return [segment for segment in emitted if segment]

    def finish(self) -> list[str]:
        if not self.buffer:
            return []
        remaining = self.buffer
        self.buffer = ""
        return [remaining]

    def _find_flush_index(self) -> int | None:
        for index, character in enumerate(self.buffer):
            if character in "。！？；～~…\n":
                return index + 1
            if character in "，、" and index + 1 >= self.min_soft_pause_chars:
                return index + 1

        if len(self.buffer) >= self.max_buffer_chars:
            return self.max_buffer_chars

        return None

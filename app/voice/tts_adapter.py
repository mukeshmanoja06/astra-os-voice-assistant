"""Pluggable Low-Latency TTS Adapter with Barge-In Cancellation."""

from __future__ import annotations

from collections.abc import Generator


class TTSAdapter:
    """Streams response text in sentence/phrase chunks for low first-audio latency."""

    def __init__(self, provider: str = "browser_tts") -> None:
        self.provider = provider
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def reset(self) -> None:
        self._cancelled = False

    def stream_chunks(self, text: str) -> Generator[str, None, None]:
        self.reset()
        # Split on sentence boundaries for immediate first-audio chunking
        words = text.split()
        buf: list[str] = []
        for w in words:
            if self._cancelled:
                break
            buf.append(w)
            if w.endswith((".", "?", "!")) or len(buf) >= 12:
                yield " ".join(buf)
                buf.clear()
        if buf and not self._cancelled:
            yield " ".join(buf)

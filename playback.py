"""Single event-loop playback controller. No network or device dependencies."""
from __future__ import annotations

import asyncio
import math
from typing import Callable, Protocol


class Source(Protocol):
    """One attempt. start and stop must be nonblocking, with no internal retries."""

    def start(self, on_frame: Callable[[], None], on_error: Callable[[], None]) -> None:
        """Report decoded frames, and report errors or EOF via on_error."""
        ...

    def stop(self) -> None:
        """Cancel all pending work and release even a partially opened source."""
        ...


class Timer(Protocol):
    def cancel(self) -> None: ...


class Clock(Protocol):
    def call_later(self, delay: float, callback: Callable[[], None]) -> Timer: ...


class Playback:
    """Use one instance per camera. Dispatch all calls on the same event loop."""

    def __init__(self, factory: Callable[[], Source], *, clock: Clock | None = None,
                 first_frame: float = 15, stall: float = 10, limit: float = 60):
        for value in (first_frame, stall, limit):
            if not math.isfinite(value) or value <= 0:
                raise ValueError("timeouts must be finite positive seconds")
        self._factory = factory
        self._clock = clock if clock is not None else asyncio.get_running_loop()
        self._first, self._stall, self._limit = first_frame, stall, limit
        self._state = "idle"
        self._source: Source | None = None
        self._attempt = 0
        self._watchdog: Timer | None = None
        self._cap: Timer | None = None

    @property
    def state(self) -> str:
        return self._state

    def manual_play(self) -> bool:
        """Return whether a click was accepted, even if startup immediately fails."""
        if self._state in ("starting", "playing", "stopping", "release_failed"):
            return False
        self._attempt += 1
        attempt = self._attempt
        self._state = "starting"
        try:
            self._cap = self._clock.call_later(
                self._limit, lambda: self._finish(attempt, "limit"))
            self._watchdog = self._clock.call_later(
                self._first, lambda: self._finish(attempt, "first_frame_timeout"))
            self._source = self._factory()
            self._source.start(lambda: self._frame(attempt),
                               lambda: self._finish(attempt, "failed"))
        except Exception:
            self._finish(attempt, "failed")
        return True

    def close(self) -> None:
        self._finish(self._attempt, "idle")

    def _active(self, attempt: int) -> bool:
        return attempt == self._attempt and self._state in ("starting", "playing")

    def _frame(self, attempt: int) -> None:
        if not self._active(attempt):
            return
        self._state = "playing"
        if self._watchdog is not None:
            self._watchdog.cancel()
        self._watchdog = self._clock.call_later(
            self._stall, lambda: self._finish(attempt, "stalled"))

    def _finish(self, attempt: int, reason: str) -> None:
        if not self._active(attempt):
            return
        self._state = "stopping"  # Ignore callbacks emitted during stop().
        for timer in (self._watchdog, self._cap):
            if timer is not None:
                timer.cancel()
        self._watchdog = self._cap = None
        if self._source is not None:
            try:
                self._source.stop()
            except Exception:
                self._state = "release_failed"  # Never overlap an unconfirmed stop.
                return
            self._source = None
        self._state = reason

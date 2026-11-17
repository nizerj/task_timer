"""Timing of the current work session, independent of any task bookkeeping."""

import time
from typing import Callable, Optional


class Stopwatch:
    """A pausable stopwatch.

    States: stopped (``is_active`` False), running, or paused. ``elapsed()``
    returns the seconds accumulated in the current session, and 0 when stopped.
    ``clock`` can be injected for deterministic tests; it defaults to
    ``time.time`` (looked up at call time so it can be patched).
    """

    def __init__(self, clock: Optional[Callable[[], float]] = None):
        self._clock = clock
        self.is_running: bool = False
        self.is_paused: bool = False
        self.start_epoch: Optional[float] = None
        self.accumulated_seconds: float = 0.0
        # Increases with every start(): identifies one work session (pausing
        # and resuming keep the same session).
        self.session_id: int = 0
        # Clock time when the current session started (kept across pauses).
        self.session_started_at: Optional[float] = None

    def _now(self) -> float:
        return self._clock() if self._clock is not None else time.time()

    @property
    def is_active(self) -> bool:
        """True while a session is in progress (running or paused)."""
        return self.is_running or self.is_paused

    def start(self) -> None:
        """Start a brand-new session from zero."""
        self.session_id += 1
        self.is_running = True
        self.is_paused = False
        self.start_epoch = self._now()
        self.session_started_at = self.start_epoch
        self.accumulated_seconds = 0.0

    def resume(self) -> None:
        """Continue a paused session, keeping the time accumulated so far."""
        self.is_running = True
        self.is_paused = False
        self.start_epoch = self._now()

    def pause(self) -> None:
        """Freeze the session; ``elapsed()`` stays constant until resumed."""
        if self.start_epoch is not None:
            self.accumulated_seconds += max(0.0, self._now() - self.start_epoch)
        self.start_epoch = None
        self.is_running = False
        self.is_paused = True

    def reset(self) -> None:
        """Stop and discard the current session."""
        self.is_running = False
        self.is_paused = False
        self.start_epoch = None
        self.accumulated_seconds = 0.0

    def now(self) -> float:
        return self._now()

    def elapsed(self) -> float:
        """Seconds in the current session (0 when stopped)."""
        if not self.is_active:
            return 0.0
        elapsed = self.accumulated_seconds
        if self.is_running and self.start_epoch is not None:
            elapsed += max(0.0, self._now() - self.start_epoch)
        return elapsed

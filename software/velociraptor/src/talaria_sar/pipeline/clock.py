"""Clocks: one for real time, one that only moves when you tell it to.

Why two? The pipeline has timeouts and a radio-link simulator, both of which
depend on "what time is it now?". If they asked the computer's real clock,
every test of a slow radio would really have to wait. With a ``VirtualClock``
a 10-minute flight over a weak link runs in a few seconds and gives exactly the
same answer every time.

Every part of the pipeline takes a clock and only ever asks it for the time.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta


class Clock:
    """Interface: seconds since the clock started, and the matching UTC time."""

    def now_s(self) -> float:
        raise NotImplementedError

    def utc_now(self) -> datetime:
        raise NotImplementedError


class RealClock(Clock):
    """The computer's own clock. Use this when running over real sockets."""

    def __init__(self) -> None:
        self._start = time.monotonic()

    def now_s(self) -> float:
        # monotonic = a stopwatch that never jumps (unlike the wall clock,
        # which can be changed by the system while the program runs).
        return time.monotonic() - self._start

    def utc_now(self) -> datetime:
        return datetime.now(UTC)


class VirtualClock(Clock):
    """A pretend clock for simulations and tests. Time moves only via ``advance``."""

    def __init__(self, start_utc: datetime | None = None) -> None:
        self._now_s = 0.0
        self._start_utc = start_utc or datetime(2026, 1, 1, tzinfo=UTC)

    def now_s(self) -> float:
        return self._now_s

    def utc_now(self) -> datetime:
        return self._start_utc + timedelta(seconds=self._now_s)

    def advance(self, seconds: float) -> None:
        """Move the clock forward. Going backwards is not allowed."""
        if seconds < 0:
            raise ValueError("time cannot go backwards")
        self._now_s += seconds

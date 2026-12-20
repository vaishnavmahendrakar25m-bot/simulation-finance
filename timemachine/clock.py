"""The time machine's clock: simulated market time that runs at a chosen speed.

Time only moves forward, so you can never see a price before the replay
reaches it.
"""
from __future__ import annotations

import time as _time
from typing import Callable


class SimClock:
    def __init__(self, start: int, end: int, wall: Callable[[], float] = _time.monotonic):
        self.start = start
        self.end = end
        self._wall = wall
        self._sim = float(start)
        self.speed = 1.0
        self.running = False
        self._anchor_wall = wall()
        self._anchor_sim = float(start)

    def now(self) -> float:
        if self.running:
            self._sim = min(self.end, self._anchor_sim + (self._wall() - self._anchor_wall) * self.speed)
            if self._sim >= self.end:
                self.running = False
        return self._sim

    def _reanchor(self) -> None:
        self._anchor_sim = self.now()
        self._anchor_wall = self._wall()

    def play(self) -> None:
        if self.now() >= self.end:
            return
        self._reanchor()
        self.running = True

    def pause(self) -> None:
        self.now()
        self.running = False

    def set_speed(self, speed: float) -> None:
        self._reanchor()
        self.speed = max(0.1, min(float(speed), 3600.0))

    def advance(self, seconds: float) -> None:
        """Jump forward (never backward)."""
        self.jump_to(self.now() + max(0.0, seconds))

    def jump_to(self, t: float) -> None:
        cur = self.now()
        self._sim = min(self.end, max(cur, float(t)))
        self._anchor_sim = self._sim
        self._anchor_wall = self._wall()
        if self._sim >= self.end:
            self.running = False

    @property
    def finished(self) -> bool:
        return self.now() >= self.end

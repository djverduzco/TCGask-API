"""Circuit breaker: 5 fallas en 30 s abren el circuito durante 30 s."""

import time
from collections import deque


class CircuitBreaker:
    def __init__(self, failures: int = 5, window: float = 30.0, reset_after: float = 30.0, clock=time.monotonic):
        self.max_failures = failures
        self.window = window
        self.reset_after = reset_after
        self._clock = clock
        self._failures: deque[float] = deque()
        self._opened_at: float | None = None

    @property
    def state(self) -> str:
        if self._opened_at is None:
            return "closed"
        if self._clock() - self._opened_at >= self.reset_after:
            return "half_open"
        return "open"

    def allow(self) -> bool:
        # En half_open se deja pasar una solicitud de prueba.
        return self.state != "open"

    def record_success(self) -> None:
        self._failures.clear()
        self._opened_at = None

    def record_failure(self) -> None:
        now = self._clock()
        if self.state == "half_open":
            self._opened_at = now
            return
        self._failures.append(now)
        while self._failures and now - self._failures[0] > self.window:
            self._failures.popleft()
        if len(self._failures) >= self.max_failures:
            self._opened_at = now
            self._failures.clear()

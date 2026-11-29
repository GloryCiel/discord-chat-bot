"""Per-user limit on how fast AI chat messages are accepted."""

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    retry_after_seconds: float = 0.0
    # True only for the first rejection in a row, so the user is told once.
    first_rejection: bool = False


class UserRateLimiter:
    """Accept at most ``max_messages`` per user in any ``window_seconds``.

    A ``max_messages`` of zero or less turns the limit off.
    """

    def __init__(
        self,
        max_messages: int,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._max_messages = max_messages
        self._window_seconds = window_seconds
        self._clock = clock
        self._accepted_at: dict[int, deque[float]] = {}
        self._rejected_users: set[int] = set()

    def check(self, user_id: int) -> RateLimitResult:
        """Count one message from the user, or reject it without counting."""
        if self._max_messages <= 0:
            return RateLimitResult(allowed=True)

        now = self._clock()
        accepted_at = self._accepted_at.setdefault(user_id, deque())
        while accepted_at and now - accepted_at[0] >= self._window_seconds:
            accepted_at.popleft()

        if len(accepted_at) < self._max_messages:
            accepted_at.append(now)
            self._rejected_users.discard(user_id)
            return RateLimitResult(allowed=True)

        first_rejection = user_id not in self._rejected_users
        self._rejected_users.add(user_id)
        return RateLimitResult(
            allowed=False,
            retry_after_seconds=accepted_at[0] + self._window_seconds - now,
            first_rejection=first_rejection,
        )

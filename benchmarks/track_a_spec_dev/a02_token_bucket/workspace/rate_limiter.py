"""Token Bucket Rate Limiter module."""

from __future__ import annotations

import time
from collections.abc import Callable


class TokenBucket:
    def __init__(
        self,
        capacity: float,
        refill_rate: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        raise NotImplementedError

    def available_tokens(self) -> float:
        raise NotImplementedError

    def allow(self, cost: float = 1.0) -> bool:
        raise NotImplementedError

    def time_until_available(self, cost: float = 1.0) -> float:
        raise NotImplementedError

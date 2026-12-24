"""TTL-Aware LRU Cache module."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any


class TTLLRUCache:
    def __init__(
        self,
        capacity: int,
        default_ttl: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        raise NotImplementedError

    def put(self, key: str, value: Any, ttl: float | None = None) -> None:
        raise NotImplementedError

    def get(self, key: str, default: Any = None) -> Any:
        raise NotImplementedError

    def size(self) -> int:
        raise NotImplementedError

"""Transactional in-memory KV store with Write-Ahead Log replay."""

from __future__ import annotations

from typing import Any


class TransactionalKV:
    def __init__(self) -> None:
        raise NotImplementedError

    def get(self, key: str, default: Any = None) -> Any:
        raise NotImplementedError

    def set(self, key: str, value: Any) -> None:
        raise NotImplementedError

    def delete(self, key: str) -> bool:
        raise NotImplementedError

    def begin(self) -> None:
        raise NotImplementedError

    def commit(self) -> None:
        raise NotImplementedError

    def rollback(self) -> None:
        raise NotImplementedError

    def wal_entries(self) -> list[tuple[str, str, Any]]:
        raise NotImplementedError

    @classmethod
    def from_wal(cls, entries: list[tuple[str, str, Any]]) -> TransactionalKV:
        raise NotImplementedError

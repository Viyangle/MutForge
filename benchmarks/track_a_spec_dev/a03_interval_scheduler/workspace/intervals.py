"""Interval merging, conflict detection, and free-slot scheduling."""

from __future__ import annotations

Interval = tuple[int, int]


def merge_intervals(intervals: list[Interval]) -> list[Interval]:
    raise NotImplementedError


def has_conflict(intervals: list[Interval]) -> bool:
    raise NotImplementedError


def find_free_slots(
    busy: list[Interval],
    window: Interval,
    min_duration: int = 1,
) -> list[Interval]:
    raise NotImplementedError

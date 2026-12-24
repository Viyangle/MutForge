"""Lightweight 5-field cron expression parser and matcher."""

from __future__ import annotations

from datetime import datetime


def matches(expr: str, dt: datetime) -> bool:
    raise NotImplementedError


def next_match(expr: str, after: datetime, max_minutes: int = 527040) -> datetime:
    raise NotImplementedError

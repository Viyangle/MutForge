"""Job data model for delayed retry queue."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Job:
    job_id: str
    payload: str
    max_attempts: int = 3
    attempts: int = 0
    next_run_at: float = 0.0
    last_error: str | None = None

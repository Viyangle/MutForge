"""Delayed retry queue with exponential backoff and DLQ."""

from __future__ import annotations

from job import Job


class RetryQueue:
    def __init__(self, base_delay: float = 1.0) -> None:
        self.base_delay = base_delay
        self._pending: list[Job] = []
        self.dead_letters: list[Job] = []

    def enqueue(self, job: Job) -> None:
        self._pending.append(job)

    def dequeue(self, now: float) -> Job | None:
        ready = [j for j in self._pending if j.next_run_at < now]
        if not ready:
            return None
        chosen = min(ready, key=lambda j: j.next_run_at)
        self._pending.remove(chosen)
        return chosen

    def nack(self, job: Job, now: float, error: str) -> None:
        job.attempts += 1
        job.last_error = error
        if job.attempts > job.max_attempts:
            self.dead_letters.append(job)
            return
        job.next_run_at = now + self.base_delay * (2 ** job.attempts)
        self._pending.append(job)

    def pending_count(self) -> int:
        return len(self._pending)

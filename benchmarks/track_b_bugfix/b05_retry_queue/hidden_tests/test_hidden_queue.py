from job import Job
from retry_queue import RetryQueue


def test_exact_due_boundary_and_backoff_and_dlq():
    q = RetryQueue(base_delay=2.0)
    job = Job("j1", "sync", max_attempts=3, next_run_at=10.0)
    q.enqueue(job)

    # Exact due boundary now == 10.0
    got = q.dequeue(now=10.0)
    assert got is not None and got.job_id == "j1"

    # Attempt 1 fails -> backoff = 2 * 2^(1-1) = 2.0 -> next_run_at = 12.0
    q.nack(got, now=10.0, error="err1")
    assert q.pending_count() == 1
    assert len(q.dead_letters) == 0
    assert q.dequeue(now=11.9) is None
    got2 = q.dequeue(now=12.0)
    assert got2 is not None

    # Attempt 2 fails -> backoff = 2 * 2^(2-1) = 4.0 -> next_run_at = 16.0
    q.nack(got2, now=12.0, error="err2")
    got3 = q.dequeue(now=16.0)
    assert got3 is not None

    # Attempt 3 fails -> attempts == max_attempts (3) -> moves directly to DLQ!
    q.nack(got3, now=16.0, error="err3")
    assert q.pending_count() == 0
    assert len(q.dead_letters) == 1
    assert q.dead_letters[0].last_error == "err3"

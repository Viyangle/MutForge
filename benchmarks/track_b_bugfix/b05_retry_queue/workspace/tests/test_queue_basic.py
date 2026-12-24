from job import Job
from retry_queue import RetryQueue


def test_enqueue_and_dequeue_after_time():
    q = RetryQueue(base_delay=2.0)
    q.enqueue(Job("j1", "send_email", next_run_at=5.0))
    assert q.dequeue(now=4.0) is None
    got = q.dequeue(now=6.0)
    assert got is not None and got.job_id == "j1"

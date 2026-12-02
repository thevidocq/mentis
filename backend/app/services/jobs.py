"""Background jobs on Redis (RQ). Tests replace the runner to execute jobs inline."""

from collections.abc import Callable
from functools import lru_cache

from app.core.config import get_settings

QUEUE = "ingest"
# Long platform jobs (reprocess, reindex). The worker always takes uploads first; reprocessing also
# pauses between documents while uploads wait (it continues as a new job behind them).
MAINTENANCE = "maintenance"

_runner: Callable[[str, str], None] | None = None


def set_runner(runner: Callable[[str, str], None] | None) -> None:
    """runner(job_name, version_id). None restores the Redis queue."""
    global _runner
    _runner = runner


@lru_cache
def redis_connection():
    from redis import Redis

    return Redis.from_url(get_settings().redis_url)


def ingest_job_id(version_id: str) -> str:
    return f"ingest-{version_id}"


def ingest_job_pending(version_id: str) -> bool:
    """True if the version's job is still waiting or running in Redis."""
    from rq.exceptions import NoSuchJobError
    from rq.job import Job, JobStatus

    try:
        job = Job.fetch(ingest_job_id(version_id), connection=redis_connection())
    except NoSuchJobError:
        return False
    return job.get_status() in (JobStatus.QUEUED, JobStatus.STARTED, JobStatus.DEFERRED, JobStatus.SCHEDULED)


def enqueue_ingest(version_id: str) -> None:
    if _runner is not None:
        _runner("ingest", version_id)
        return
    from rq import Queue

    Queue(QUEUE, connection=redis_connection()).enqueue(
        "app.worker.tasks.ingest_version",
        version_id,
        job_id=ingest_job_id(version_id),
        job_timeout=get_settings().ingest_timeout_seconds,
        result_ttl=3600,
        failure_ttl=7 * 24 * 3600,
    )


def enqueue_reindex(missing_only: bool = False) -> None:
    """`missing_only`: index again just the versions the last reindex could not index."""
    if _runner is not None:
        _runner("reindex", "missing" if missing_only else "")
        return
    from rq import Queue

    Queue(MAINTENANCE, connection=redis_connection()).enqueue(
        "app.worker.tasks.reindex_all", missing_only, job_timeout=6 * 3600, result_ttl=3600, failure_ttl=7 * 24 * 3600,
    )


def enqueue_reprocess(resume: bool = False) -> None:
    """resume: continue a reprocessing that paused for uploads (its remaining work is saved)."""
    if _runner is not None:
        _runner("reprocess", "resume" if resume else "")
        return
    from rq import Queue

    Queue(MAINTENANCE, connection=redis_connection()).enqueue(
        "app.worker.tasks.reprocess_all", resume, job_timeout=12 * 3600, result_ttl=3600, failure_ttl=7 * 24 * 3600,
    )


def uploads_waiting() -> bool:
    """True when upload jobs wait in the queue (a reprocessing then pauses for them)."""
    if _runner is not None:
        return False
    from rq import Queue

    try:
        return len(Queue(QUEUE, connection=redis_connection())) > 0
    except Exception:  # noqa: BLE001 - Redis hiccup: just keep going
        return False


def queue_health() -> dict:
    """Redis reachability, workers listening and queue length, for the status page."""
    try:
        from rq import Queue, Worker

        conn = redis_connection()
        conn.ping()
        workers = [w for w in Worker.all(connection=conn) if QUEUE in w.queue_names()]
        queued = len(Queue(QUEUE, connection=conn)) + len(Queue(MAINTENANCE, connection=conn))
        return {"redis": True, "workers": len(workers), "queued": queued}
    except Exception:  # noqa: BLE001 - any failure means the queue is not usable
        return {"redis": False, "workers": 0, "queued": 0}

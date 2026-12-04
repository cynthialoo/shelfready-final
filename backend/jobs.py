"""Background jobs for slow work (scene images, AI shopper runs). One worker, so a GPU is never shared.

POST endpoints return a job id at once; GET /jobs/{id} reports queued | running | done | failed | timeout.
A job past its time limit is reported as timeout and its late result is ignored.
"""
import asyncio
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from . import store

_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="shelfready-job")
_PROGRESS: dict[str, str] = {}      # job id -> latest progress text (in memory; shown by GET /jobs/{id})


def set_progress(job_id: str, text: str) -> None:
    _PROGRESS[job_id] = text


def get_progress(job_id: str) -> str:
    return _PROGRESS.get(job_id, "")


def submit(kind: str, product_id: str, params: dict, fn: Callable[..., Any], timeout_s: int = 1800) -> str:
    job_id = store.create_job(kind, product_id, {**params, "timeout_s": timeout_s})

    def run():
        start = time.time()
        store.update_job(job_id, "running")
        try:
            result = fn(job_id)
            if asyncio.iscoroutine(result):
                result = asyncio.run(result)
            if time.time() - start > timeout_s:
                store.update_job(job_id, "timeout", error=f"took longer than {timeout_s}s; result discarded")
            else:
                store.update_job(job_id, "done", result=result)
        except Exception as e:     # reported to the user through /jobs/{id}
            store.update_job(job_id, "failed", error=f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=3)}")

    _POOL.submit(run)
    return job_id


def wait(job_id: str, timeout: float = 60) -> dict:
    """For tests and scripts."""
    end = time.time() + timeout
    while time.time() < end:
        job = store.get_job(job_id)
        if job and job["status"] in ("done", "failed", "timeout"):
            return job
        time.sleep(0.05)
    return store.get_job(job_id)

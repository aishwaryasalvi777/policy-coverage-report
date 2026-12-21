"""Background jobs: analyses run on the server, independent of any browser tab.

* A job runs the pipeline in a worker thread and keeps every event it emits, so a page can
  leave, come back, or reload and still see the full progress (poll GET /api/jobs/{id}).
* Stop: sets the job's cancel flag; llm.py kills the running AI process / closes the stream,
  the pipeline stops between steps, and nothing half-done is saved.
* The same request (same PDF bytes, engine, re-run flag, offline flag) while a job for it is
  still running attaches to that job instead of starting another one.
* In memory only: jobs are forgotten on restart (reports and saved AI results are not).
"""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from . import config, llm, pipeline

TERMINAL = {"done", "refused", "error", "cancelled"}
MAX_KEPT = 50


@dataclass
class Job:
    id: str
    key: tuple
    label: str
    engine: str
    rerun: bool
    status: str = "queued"  # queued | running | done | refused | error | cancelled
    events: list[dict] = field(default_factory=list)
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    doc_id: str | None = None
    message: str | None = None
    cancel: threading.Event = field(default_factory=threading.Event)

    def summary(self) -> dict:
        step = next((e for e in reversed(self.events) if e["type"] == "step"), None)
        eng = next((e for e in self.events if e["type"] == "engine"), None)
        note = next((e for e in reversed(self.events) if e["type"] == "note"), None)
        return {
            "id": self.id,
            "label": self.label,
            "status": self.status,
            "engine": eng["engine"] if eng else self.engine,
            "rerun": self.rerun,
            "step": step["step"] if step else None,
            "detail": (note["message"] if note and step and note["at"] >= step["at"] else None)
            or (step["detail"] if step else ""),
            "doc_id": self.doc_id,
            "message": self.message,
            "created": self.created,
            "updated": self.updated,
            "cancel_requested": self.cancel.is_set(),
        }


class JobManager:
    def __init__(self, workers: int = 3):
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="job")

    # --- submit -----------------------------------------------------------------------

    def submit(
        self, path: Path, filename: str, label: str, *, offline: bool, engine: str,
        rerun: bool, confirm_large: bool, on_finish: Callable[[Job], None] | None = None,
    ) -> tuple[Job, bool]:  # fmt: skip
        """Start a job, or return the running one for the same request. (job, attached?)"""
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        # own_key: a run on the user's own key never attaches to one without it (or vice versa)
        key = (sha, engine, rerun, offline, bool(config.user_key()))
        with self._lock:
            for j in self._jobs.values():
                if j.key == key and j.status not in TERMINAL:
                    return j, True
            job = Job(id=uuid.uuid4().hex[:10], key=key, label=label, engine=engine, rerun=rerun)
            self._jobs[job.id] = job
            self._trim()
        ctx = contextvars.copy_context()  # isolate per-job context vars from the pool thread
        self._pool.submit(
            ctx.run, self._run, job, path, filename, offline, confirm_large, on_finish
        )
        return job, False

    def _run(
        self,
        job: Job,
        path: Path,
        filename: str,
        offline: bool,
        confirm_large: bool,
        on_finish=None,
    ):
        if job.status in TERMINAL:  # stopped while still queued: nothing to do
            return
        config.FORCE_OFFLINE.set(offline)
        llm.CANCEL.set(job.cancel)
        llm.PROGRESS.set(lambda msg: self._add(job, {"type": "note", "message": msg}))
        self._set(job, status="running")
        try:
            if job.cancel.is_set():
                self._add(job, {"type": "cancelled", "message": "Stopped before it started."})
            else:
                for ev in pipeline.run(
                    path, filename, engine=job.engine, rerun=job.rerun, confirm_large=confirm_large
                ):
                    self._add(job, ev)
        except Exception as e:  # noqa: BLE001 — a job must never be left "running" forever
            self._add(
                job, {"type": "error", "message": f"Unexpected error: {e.__class__.__name__}: {e}"}
            )
        if job.status not in TERMINAL:  # the pipeline ended without saying how
            self._add(job, {"type": "error", "message": "The analysis ended without a result."})
        if on_finish is not None:
            with contextlib.suppress(Exception):  # cleanup must never change a job's outcome
                on_finish(job)

    # --- state ------------------------------------------------------------------------

    def _add(self, job: Job, ev: dict) -> None:
        ev = ev | {"at": time.time()}
        with self._lock:
            job.events.append(ev)
            job.updated = ev["at"]
            t = ev["type"]
            if t in TERMINAL:
                job.status = t
                job.message = ev.get("message")
                if t == "done":
                    job.doc_id = ev["doc_id"]

    def _set(self, job: Job, **kw) -> None:
        with self._lock:
            for k, v in kw.items():
                setattr(job, k, v)
            job.updated = time.time()

    def _trim(self) -> None:
        done = sorted(
            (j for j in self._jobs.values() if j.status in TERMINAL), key=lambda j: j.updated
        )
        for j in done[: max(0, len(self._jobs) - MAX_KEPT)]:
            del self._jobs[j.id]

    # --- queries / control ------------------------------------------------------------

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def events(self, job_id: str, after: int = 0) -> tuple[list[dict], str] | None:
        job = self._jobs.get(job_id)
        if job is None:
            return None
        with self._lock:
            return list(job.events[after:]), job.status

    def list(self) -> list[dict]:
        with self._lock:
            jobs = sorted(self._jobs.values(), key=lambda j: j.created, reverse=True)
            return [j.summary() for j in jobs]

    def active(self) -> int:
        with self._lock:
            return sum(1 for j in self._jobs.values() if j.status not in TERMINAL)

    def cancel(self, job_id: str) -> bool:
        job = self._jobs.get(job_id)
        if job is None or job.status in TERMINAL:
            return False
        job.cancel.set()
        if (
            job.status == "queued"
        ):  # no worker has it yet: end it now instead of "stopping…" for minutes
            self._add(job, {"type": "cancelled", "message": "Stopped before it started."})
        else:
            self._add(job, {"type": "note", "message": "Stopping…"})
        return True


manager = JobManager()

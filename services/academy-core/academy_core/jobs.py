from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any

from .storage.runtime import RuntimeStore, utc_now


TERMINAL_STATUSES = {
    "cancelled",
    "cancelled_with_force",
    "completed",
    "failed",
    "interrupted",
    "cleanup_required",
}


def request_hash(payload: Any) -> str:
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


class DemoJobService:
    def __init__(self, store: RuntimeStore):
        self.store = store
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def create(self, payload: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]:
        job = self.store.create_job(
            job_type=str(payload.get("job_type", "m0_probe")),
            request_hash=request_hash(payload),
            idempotency_key=idempotency_key,
        )
        if job["status"] == "queued" and job["id"] not in self._tasks:
            self._tasks[job["id"]] = asyncio.create_task(self._run(job["id"], payload))
        return self.public_job(job)

    async def _run(self, job_id: str, payload: dict[str, Any]) -> None:
        self.store.update_job(job_id, status="running", started_at=utc_now())
        self.store.append_event(job_id, "running", {"status": "running"})
        steps = max(1, min(int(payload.get("steps", 5)), 20))
        step_delay = 3.0 if payload.get("job_type") == "m0_ui_cancel_probe" else 0.02
        for index in range(steps):
            await asyncio.sleep(step_delay)
            current = self.store.get_job(job_id)
            if not current:
                return
            if current["status"] in {"cancelling", "cancelled", "cancelled_with_force"}:
                self.store.update_job(job_id, status="cancelled", finished_at=utc_now(), retry_available=False)
                self.store.append_event(job_id, "cancelled", {"status": "cancelled"})
                return
            progress = int(((index + 1) / steps) * 100)
            self.store.update_job(job_id, progress=progress)
            self.store.append_event(job_id, "progress", {"progress": progress})
        self.store.update_job(
            job_id,
            status="completed",
            progress=100,
            finished_at=utc_now(),
            retry_available=False,
        )
        self.store.append_event(job_id, "completed", {"status": "completed", "progress": 100})

    def get(self, job_id: str) -> dict[str, Any] | None:
        job = self.store.get_job(job_id)
        return self.public_job(job) if job else None

    def cancel(self, job_id: str) -> dict[str, Any]:
        job = self.store.get_job(job_id)
        if not job:
            raise KeyError(job_id)
        if job["status"] in TERMINAL_STATUSES:
            return self.public_job(job)
        self.store.update_job(job_id, status="cancelling")
        self.store.append_event(job_id, "cancelling", {"status": "cancelling"})
        return self.get(job_id) or job

    def retry(self, job_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        job = self.store.get_job(job_id)
        if not job or not job.get("retry_available"):
            raise ValueError("job is not retryable")
        return self.create(payload or {"job_type": job["job_type"], "steps": 5})

    async def shutdown(self) -> None:
        tasks = [task for task in self._tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()

    @staticmethod
    def public_job(job: dict[str, Any] | None) -> dict[str, Any] | None:
        if job is None:
            return None
        return {key: value for key, value in job.items() if key != "events"}


def event_frame(event: dict[str, Any]) -> str:
    data = json.dumps(event["data"], ensure_ascii=False, separators=(",", ":"))
    return f"id: {event['id']}\nevent: {event['event']}\ndata: {data}\n\n"

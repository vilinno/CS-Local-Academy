from __future__ import annotations

import json
import os
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class IdempotencyKeyReusedError(ValueError):
    """同一幂等键被用于不同的请求内容。"""


class RuntimeStore:
    """M0 的核心-owned 运行时账本。

    这不是最终业务数据库模型；它只让 Sidecar 技术验证具备跨请求和重启可对账的最小状态。
    正式业务实体仍必须进入 DB-001 规定的 Alembic 迁移。
    """

    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._state: dict[str, Any] = {
            "jobs": {},
            "idempotency": {},
            "transfer_previews": {},
        }
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if isinstance(raw, dict):
            for key in self._state:
                value = raw.get(key)
                if isinstance(value, dict):
                    self._state[key] = value

    def _save(self) -> None:
        payload = json.dumps(self._state, ensure_ascii=False, sort_keys=True, indent=2)
        fd, temp_name = tempfile.mkstemp(prefix="runtime-", suffix=".tmp", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def create_job(self, *, job_type: str, request_hash: str, idempotency_key: str | None) -> dict[str, Any]:
        with self._lock:
            if idempotency_key:
                existing_id = self._state["idempotency"].get(idempotency_key)
                if existing_id:
                    existing_job = self._state["jobs"][existing_id]
                    if existing_job["request_hash"] != request_hash:
                        raise IdempotencyKeyReusedError(idempotency_key)
                    return existing_job
            job_id = str(uuid.uuid7()) if hasattr(uuid, "uuid7") else str(uuid.uuid4())
            job = {
                "id": job_id,
                "job_type": job_type,
                "request_hash": request_hash,
                "status": "queued",
                "progress": 0,
                "created_at": utc_now(),
                "started_at": None,
                "finished_at": None,
                "error_code": None,
                "retry_available": False,
                "events": [],
            }
            self._state["jobs"][job_id] = job
            if idempotency_key:
                self._state["idempotency"][idempotency_key] = job_id
            self.append_event(job_id, "queued", {"status": "queued"})
            self._save()
            return job

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._state["jobs"].get(job_id)
            return json.loads(json.dumps(job)) if job else None

    def update_job(self, job_id: str, **updates: Any) -> dict[str, Any]:
        with self._lock:
            job = self._state["jobs"][job_id]
            job.update(updates)
            self._save()
            return json.loads(json.dumps(job))

    def append_event(self, job_id: str, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            job = self._state["jobs"][job_id]
            sequence = len(job["events"]) + 1
            event = {
                "id": sequence,
                "event": event_type,
                "data": payload,
                "created_at": utc_now(),
            }
            job["events"].append(event)
            self._save()
            return json.loads(json.dumps(event))

    def events_after(self, job_id: str, last_event_id: int) -> list[dict[str, Any]]:
        with self._lock:
            job = self._state["jobs"].get(job_id)
            if not job:
                return []
            return [
                json.loads(json.dumps(event))
                for event in job["events"]
                if event["id"] > last_event_id
            ]

    def create_transfer_preview(self, preview: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._state["transfer_previews"][preview["id"]] = preview
            self._save()
            return json.loads(json.dumps(preview))

    def get_transfer_preview(self, preview_id: str) -> dict[str, Any] | None:
        with self._lock:
            value = self._state["transfer_previews"].get(preview_id)
            return json.loads(json.dumps(value)) if value else None

    def list_transfer_previews(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                json.loads(json.dumps(value))
                for value in self._state["transfer_previews"].values()
            ]

    def update_transfer_preview(self, preview_id: str, **updates: Any) -> dict[str, Any]:
        with self._lock:
            value = self._state["transfer_previews"][preview_id]
            value.update(updates)
            self._save()
            return json.loads(json.dumps(value))

    def reconcile_jobs(self) -> list[str]:
        interrupted: list[str] = []
        with self._lock:
            for job_id, job in self._state["jobs"].items():
                if job["status"] in {"awaiting_credential", "queued", "running", "cancelling"}:
                    job.update(
                        status="interrupted",
                        finished_at=utc_now(),
                        retry_available=True,
                    )
                    job["events"].append(
                        {
                            "id": len(job["events"]) + 1,
                            "event": "interrupted",
                            "data": {"status": "interrupted"},
                            "created_at": utc_now(),
                        }
                    )
                    interrupted.append(job_id)
            if interrupted:
                self._save()
        return interrupted

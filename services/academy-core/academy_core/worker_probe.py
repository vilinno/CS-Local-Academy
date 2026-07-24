from __future__ import annotations

import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .runner import RunnerLimits, build_detached_run_command, job_container_name
from .storage.runtime import RuntimeStore, utc_now


DockerInvoker = Callable[..., subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class DockerJobSpec:
    image: str
    workspace: Path
    command: str
    args: list[str]
    limits: RunnerLimits = RunnerLimits()


def run_docker_command(
    command: list[str], *, timeout: int = 30, check: bool = False
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=check,
    )


class DockerJobWorker:
    """M0-only worker probe connecting a Docker container to a persisted Job."""

    def __init__(
        self,
        store: RuntimeStore,
        docker: DockerInvoker = run_docker_command,
        *,
        auto_monitor: bool = True,
        poll_interval: float = 0.1,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.store = store
        self.docker = docker
        self.auto_monitor = auto_monitor
        self.poll_interval = poll_interval
        self.clock = clock
        self._stop_events: dict[str, threading.Event] = {}
        self._monitor_threads: dict[str, threading.Thread] = {}

    def start(self, job_id: str, spec: DockerJobSpec) -> dict:
        job = self.store.get_job(job_id)
        if not job:
            raise KeyError(job_id)
        if job["status"] != "queued":
            raise ValueError("job is not queued")
        if not spec.workspace.is_absolute() or not spec.workspace.is_dir():
            raise ValueError("worker workspace must be an existing absolute directory")

        command = build_detached_run_command(
            image=spec.image,
            workspace=spec.workspace,
            command=spec.command,
            args=spec.args,
            job_id=job_id,
            limits=spec.limits,
        )
        result = self.docker(command, timeout=30, check=False)
        if result.returncode != 0:
            self.store.update_job(
                job_id,
                status="failed",
                finished_at=utc_now(),
                error_code="RUNNER_START_FAILED",
                retry_available=True,
            )
            self.store.append_event(job_id, "failed", {"status": "failed", "error_code": "RUNNER_START_FAILED"})
            raise RuntimeError("Docker worker failed to start")

        self.store.update_job(job_id, status="running", started_at=utc_now())
        self.store.append_event(job_id, "worker_started", {"status": "running", "runner": "docker"})
        if self.auto_monitor:
            stop_event = threading.Event()
            monitor = threading.Thread(
                target=self.monitor,
                args=(job_id, spec),
                kwargs={"stop_event": stop_event, "started_at": self.clock()},
                daemon=True,
                name=f"academy-monitor-{job_id}",
            )
            self._stop_events[job_id] = stop_event
            self._monitor_threads[job_id] = monitor
            monitor.start()
        return self.store.get_job(job_id) or job

    def monitor(
        self,
        job_id: str,
        spec: DockerJobSpec,
        *,
        stop_event: threading.Event | None = None,
        started_at: float | None = None,
    ) -> dict:
        event = stop_event or threading.Event()
        deadline = (self.clock() if started_at is None else started_at) + spec.limits.timeout_seconds
        name = job_container_name(job_id)
        try:
            while True:
                job = self.store.get_job(job_id)
                if not job or job["status"] in {
                    "completed",
                    "failed",
                    "cancelled",
                    "cancelled_with_force",
                    "interrupted",
                    "cleanup_required",
                }:
                    return job or {}
                if self.clock() >= deadline:
                    return self._terminate_for_limit(job_id, name, "RUNNER_TIMEOUT")

                logs = self.docker(["docker", "logs", name], timeout=15, check=False)
                if logs.returncode == 0:
                    output_size = len(logs.stdout.encode("utf-8")) + len(logs.stderr.encode("utf-8"))
                    if output_size > spec.limits.output_bytes:
                        return self._terminate_for_limit(job_id, name, "RUNNER_OUTPUT_LIMIT")

                running = self.docker(
                    ["docker", "inspect", "--format={{.State.Running}}", name],
                    timeout=15,
                    check=False,
                )
                if running.returncode != 0 or running.stdout.strip().lower() == "false":
                    self.store.update_job(
                        job_id,
                        status="completed",
                        progress=100,
                        finished_at=utc_now(),
                        retry_available=False,
                    )
                    self.store.append_event(
                        job_id,
                        "completed",
                        {"status": "completed", "progress": 100},
                    )
                    return self.store.get_job(job_id) or {}
                if event.wait(self.poll_interval):
                    return self.store.get_job(job_id) or {}
        finally:
            self._stop_events.pop(job_id, None)
            self._monitor_threads.pop(job_id, None)

    def _terminate_for_limit(self, job_id: str, name: str, error_code: str) -> dict:
        stopped = self.docker(["docker", "stop", "--time=1", name], timeout=15, check=False)
        if stopped.returncode != 0:
            removed = self.docker(["docker", "rm", "-f", name], timeout=15, check=False)
            if removed.returncode != 0:
                self.store.update_job(
                    job_id,
                    status="cleanup_required",
                    finished_at=utc_now(),
                    error_code=error_code,
                    retry_available=False,
                )
                self.store.append_event(
                    job_id,
                    "cleanup_required",
                    {"status": "cleanup_required", "error_code": error_code},
                )
                return self.store.get_job(job_id) or {}
        self.store.update_job(
            job_id,
            status="failed",
            finished_at=utc_now(),
            error_code=error_code,
            retry_available=False,
        )
        self.store.append_event(
            job_id,
            "failed",
            {"status": "failed", "error_code": error_code},
        )
        return self.store.get_job(job_id) or {}

    def cancel(self, job_id: str) -> dict:
        job = self.store.get_job(job_id)
        if not job:
            raise KeyError(job_id)
        if job["status"] in {
            "completed",
            "failed",
            "cancelled",
            "cancelled_with_force",
            "interrupted",
            "cleanup_required",
        }:
            return job

        if stop_event := self._stop_events.get(job_id):
            stop_event.set()
        self.store.update_job(job_id, status="cancelling")
        self.store.append_event(job_id, "cancelling", {"status": "cancelling"})
        name = job_container_name(job_id)
        stopped = self.docker(["docker", "stop", "--time=1", name], timeout=15, check=False)
        forced = False
        if stopped.returncode != 0:
            forced = True
            removed = self.docker(["docker", "rm", "-f", name], timeout=15, check=False)
            if removed.returncode != 0:
                self.store.update_job(
                    job_id,
                    status="cleanup_required",
                    finished_at=utc_now(),
                    error_code="RUNNER_CANCEL_FAILED",
                    retry_available=False,
                )
                self.store.append_event(
                    job_id,
                    "cleanup_required",
                    {"status": "cleanup_required", "error_code": "RUNNER_CANCEL_FAILED"},
                )
                raise RuntimeError("Docker worker could not be cancelled")

        status = "cancelled_with_force" if forced else "cancelled"
        self.store.update_job(job_id, status=status, finished_at=utc_now(), retry_available=False)
        self.store.append_event(job_id, status, {"status": status, "forced": forced})
        return self.store.get_job(job_id) or job

    def reconcile_after_restart(self) -> list[str]:
        interrupted = self.store.reconcile_jobs()
        self.cleanup_job_ids(interrupted)
        return interrupted

    def cleanup_job_ids(self, job_ids: list[str]) -> None:
        """清理已由持久化账本确认归属本应用的容器。"""
        for job_id in job_ids:
            removed = self._cleanup_by_job_label(job_id)
            self.store.append_event(
                job_id,
                "worker_reconciled",
                {"status": "interrupted", "containers_removed": removed},
            )

    def _cleanup_by_job_label(self, job_id: str) -> int:
        listed = self.docker(
            ["docker", "ps", "-aq", "--filter", f"label=academy.job_id={job_id}"],
            timeout=15,
            check=False,
        )
        if listed.returncode != 0:
            raise RuntimeError("Docker worker reconciliation could not list containers")
        container_ids = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
        for container_id in container_ids:
            removed = self.docker(["docker", "rm", "-f", container_id], timeout=15, check=False)
            if removed.returncode != 0:
                raise RuntimeError("Docker worker reconciliation could not remove a container")
        return len(container_ids)

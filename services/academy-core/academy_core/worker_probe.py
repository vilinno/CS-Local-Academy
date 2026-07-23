from __future__ import annotations

import subprocess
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

    def __init__(self, store: RuntimeStore, docker: DockerInvoker = run_docker_command):
        self.store = store
        self.docker = docker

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
        return self.store.get_job(job_id) or job

    def cancel(self, job_id: str) -> dict:
        job = self.store.get_job(job_id)
        if not job:
            raise KeyError(job_id)
        if job["status"] in {"completed", "failed", "cancelled", "cancelled_with_force", "interrupted"}:
            return job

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
                    status="failed",
                    finished_at=utc_now(),
                    error_code="RUNNER_CANCEL_FAILED",
                    retry_available=True,
                )
                self.store.append_event(
                    job_id,
                    "failed",
                    {"status": "failed", "error_code": "RUNNER_CANCEL_FAILED"},
                )
                raise RuntimeError("Docker worker could not be cancelled")

        status = "cancelled_with_force" if forced else "cancelled"
        self.store.update_job(job_id, status=status, finished_at=utc_now(), retry_available=False)
        self.store.append_event(job_id, status, {"status": status, "forced": forced})
        return self.store.get_job(job_id) or job

    def reconcile_after_restart(self) -> list[str]:
        interrupted = self.store.reconcile_jobs()
        for job_id in interrupted:
            removed = self._cleanup_by_job_label(job_id)
            self.store.append_event(
                job_id,
                "worker_reconciled",
                {"status": "interrupted", "containers_removed": removed},
            )
        return interrupted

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

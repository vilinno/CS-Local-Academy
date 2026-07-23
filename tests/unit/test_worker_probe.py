from __future__ import annotations

import subprocess

from academy_core.runner import RunnerLimits
from academy_core.storage.runtime import RuntimeStore
from academy_core.worker_probe import DockerJobSpec, DockerJobWorker


class FakeDocker:
    def __init__(self):
        self.calls: list[list[str]] = []

    def __call__(self, command: list[str], *, timeout: int, check: bool):
        self.calls.append(command)
        if command[1:2] == ["ps"]:
            return subprocess.CompletedProcess(command, 0, stdout="container-id\n", stderr="")
        return subprocess.CompletedProcess(command, 0, stdout="container-id\n", stderr="")


def test_worker_binds_docker_lifecycle_to_job_and_reconciles_after_restart(tmp_path):
    ledger = tmp_path / "m0-runtime.json"
    store = RuntimeStore(ledger)
    docker = FakeDocker()
    worker = DockerJobWorker(store, docker)
    spec = DockerJobSpec(
        image="python:3.12-slim@sha256:" + "a" * 64,
        workspace=tmp_path,
        command="python",
        args=["-c", "print('probe')"],
        limits=RunnerLimits(memory_mb=128, cpu_count=0.5, pids_limit=32, tmpfs_mb=16),
    )

    cancelled_job = store.create_job(job_type="m0_docker_probe", request_hash="a" * 64, idempotency_key=None)
    worker.start(cancelled_job["id"], spec)
    assert store.get_job(cancelled_job["id"])["status"] == "running"
    assert any(f"--label=academy.job_id={cancelled_job['id']}" in call for call in docker.calls)
    assert worker.cancel(cancelled_job["id"])["status"] == "cancelled"

    residual_job = store.create_job(job_type="m0_docker_probe", request_hash="b" * 64, idempotency_key=None)
    worker.start(residual_job["id"], spec)
    restarted_store = RuntimeStore(ledger)
    restarted_worker = DockerJobWorker(restarted_store, docker)
    assert restarted_worker.reconcile_after_restart() == [residual_job["id"]]
    reconciled = restarted_store.get_job(residual_job["id"])
    assert reconciled["status"] == "interrupted"
    assert reconciled["events"][-1]["event"] == "worker_reconciled"
    assert reconciled["events"][-1]["data"]["containers_removed"] == 1

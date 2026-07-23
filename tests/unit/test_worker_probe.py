from __future__ import annotations

import subprocess

from academy_core.runner import RunnerLimits
from academy_core.storage.runtime import RuntimeStore
from academy_core.worker_probe import DockerJobSpec, DockerJobWorker


class FakeDocker:
    def __init__(self, *, logs: str = "container-id\n"):
        self.calls: list[list[str]] = []
        self.logs = logs

    def __call__(self, command: list[str], *, timeout: int, check: bool):
        self.calls.append(command)
        if command[1:2] == ["ps"]:
            return subprocess.CompletedProcess(command, 0, stdout="container-id\n", stderr="")
        if command[1:2] == ["logs"]:
            return subprocess.CompletedProcess(command, 0, stdout=self.logs, stderr="")
        if command[1:2] == ["inspect"]:
            return subprocess.CompletedProcess(command, 0, stdout="true\n", stderr="")
        return subprocess.CompletedProcess(command, 0, stdout="container-id\n", stderr="")


def test_worker_binds_docker_lifecycle_to_job_and_reconciles_after_restart(tmp_path):
    ledger = tmp_path / "m0-runtime.json"
    store = RuntimeStore(ledger)
    docker = FakeDocker()
    worker = DockerJobWorker(store, docker, auto_monitor=False)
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
    assert any("--log-driver=local" in call for call in docker.calls)
    assert any("--label=academy.timeout_seconds=30" in call for call in docker.calls)
    assert any("--label=academy.output_bytes=1048576" in call for call in docker.calls)
    assert worker.cancel(cancelled_job["id"])["status"] == "cancelled"

    residual_job = store.create_job(job_type="m0_docker_probe", request_hash="b" * 64, idempotency_key=None)
    worker.start(residual_job["id"], spec)
    restarted_store = RuntimeStore(ledger)
    restarted_worker = DockerJobWorker(restarted_store, docker, auto_monitor=False)
    assert restarted_worker.reconcile_after_restart() == [residual_job["id"]]
    reconciled = restarted_store.get_job(residual_job["id"])
    assert reconciled["status"] == "interrupted"
    assert reconciled["events"][-1]["event"] == "worker_reconciled"
    assert reconciled["events"][-1]["data"]["containers_removed"] == 1


def test_worker_enforces_timeout_and_output_limits(tmp_path):
    timeout_store = RuntimeStore(tmp_path / "timeout-runtime.json")
    timeout_docker = FakeDocker()
    timeout_worker = DockerJobWorker(
        timeout_store,
        timeout_docker,
        auto_monitor=False,
        clock=lambda: 2.0,
    )
    timeout_spec = DockerJobSpec(
        image="python:3.12-slim@sha256:" + "a" * 64,
        workspace=tmp_path,
        command="python",
        args=["-c", "print('probe')"],
        limits=RunnerLimits(timeout_seconds=1, output_bytes=64),
    )
    timeout_job = timeout_store.create_job(
        job_type="m0_timeout_probe",
        request_hash="c" * 64,
        idempotency_key=None,
    )
    timeout_worker.start(timeout_job["id"], timeout_spec)
    timed_out = timeout_worker.monitor(timeout_job["id"], timeout_spec, started_at=0.0)
    assert timed_out["status"] == "failed"
    assert timed_out["error_code"] == "RUNNER_TIMEOUT"
    assert ["docker", "stop", "--time=1", f"academy-job-{timeout_job['id']}"] in timeout_docker.calls

    output_store = RuntimeStore(tmp_path / "output-runtime.json")
    output_docker = FakeDocker(logs="0123456789")
    output_worker = DockerJobWorker(
        output_store,
        output_docker,
        auto_monitor=False,
        clock=lambda: 0.0,
    )
    output_spec = DockerJobSpec(
        image="python:3.12-slim@sha256:" + "b" * 64,
        workspace=tmp_path,
        command="python",
        args=["-c", "print('probe')"],
        limits=RunnerLimits(timeout_seconds=30, output_bytes=4),
    )
    output_job = output_store.create_job(
        job_type="m0_output_probe",
        request_hash="d" * 64,
        idempotency_key=None,
    )
    output_worker.start(output_job["id"], output_spec)
    output_limited = output_worker.monitor(output_job["id"], output_spec, started_at=0.0)
    assert output_limited["status"] == "failed"
    assert output_limited["error_code"] == "RUNNER_OUTPUT_LIMIT"

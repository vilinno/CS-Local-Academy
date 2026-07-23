from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "academy-core"))
sys.path.insert(0, str(ROOT / "scripts"))

from academy_core.storage.runtime import RuntimeStore  # noqa: E402
from academy_core.runner import RunnerLimits  # noqa: E402
from academy_core.worker_probe import DockerJobSpec, DockerJobWorker  # noqa: E402
from docker_m0_harness import (  # noqa: E402
    PROBE_MARKER,
    PROBE_PROGRAM,
    assert_restrictions,
    inspect_container,
    resolve_local_digest,
    run_docker,
    wait_until_removed,
    wait_for_probe,
)


def wait_for_job_status(
    store: RuntimeStore,
    job_id: str,
    expected: set[str],
    timeout_seconds: float = 15,
) -> dict:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        job = store.get_job(job_id)
        if job and job["status"] in expected:
            return job
        time.sleep(0.05)
    raise RuntimeError(f"Job {job_id} did not reach one of {sorted(expected)}")


def verify(image: str) -> dict[str, object]:
    digest = resolve_local_digest(image)
    data_dir = ROOT / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="docker-job-m0-", dir=data_dir) as temporary:
        workspace = Path(temporary).resolve()
        ledger = workspace / "m0-runtime.json"
        store = RuntimeStore(ledger)
        worker = DockerJobWorker(store)
        spec = DockerJobSpec(
            image=digest,
            workspace=workspace,
            command="python",
            args=["-c", PROBE_PROGRAM],
            limits=RunnerLimits(memory_mb=128, cpu_count=0.5, pids_limit=32, tmpfs_mb=16),
        )

        graceful = store.create_job(
            job_type="m0_docker_probe", request_hash="a" * 64, idempotency_key=None
        )
        worker.start(graceful["id"], spec)
        graceful_name = f"academy-job-{graceful['id']}"
        wait_for_probe(graceful_name)
        assert PROBE_MARKER in run_docker(["logs", graceful_name]).stdout
        assert_restrictions(inspect_container(graceful_name), job_id=graceful["id"])
        cancelled = worker.cancel(graceful["id"])
        if cancelled["status"] != "cancelled":
            raise RuntimeError(f"Unexpected graceful cancellation status: {cancelled['status']}")
        wait_until_removed(graceful_name)

        residual = store.create_job(
            job_type="m0_docker_probe", request_hash="b" * 64, idempotency_key=None
        )
        worker.start(residual["id"], spec)
        residual_name = f"academy-job-{residual['id']}"
        wait_for_probe(residual_name)

        restarted_store = RuntimeStore(ledger)
        restarted_worker = DockerJobWorker(restarted_store)
        interrupted = restarted_worker.reconcile_after_restart()
        if interrupted != [residual["id"]]:
            raise RuntimeError(f"Unexpected interrupted jobs: {interrupted}")
        reconciled = restarted_store.get_job(residual["id"])
        if not reconciled or reconciled["status"] != "interrupted":
            raise RuntimeError("Restart reconciliation did not interrupt the Docker job")
        if reconciled["events"][-1]["event"] != "worker_reconciled":
            raise RuntimeError("Restart reconciliation did not record worker evidence")
        wait_until_removed(residual_name)

        timeout_job = store.create_job(
            job_type="m0_timeout_probe", request_hash="c" * 64, idempotency_key=None
        )
        timeout_spec = DockerJobSpec(
            image=digest,
            workspace=workspace,
            command="python",
            args=["-c", "import time; time.sleep(300)"],
            limits=RunnerLimits(
                timeout_seconds=1,
                output_bytes=1_048_576,
                memory_mb=128,
                cpu_count=0.5,
                pids_limit=32,
                tmpfs_mb=16,
            ),
        )
        worker.start(timeout_job["id"], timeout_spec)
        timed_out = wait_for_job_status(store, timeout_job["id"], {"failed", "cleanup_required"})
        if timed_out["status"] != "failed" or timed_out["error_code"] != "RUNNER_TIMEOUT":
            raise RuntimeError(f"Unexpected timeout result: {timed_out}")
        wait_until_removed(f"academy-job-{timeout_job['id']}")

        output_job = store.create_job(
            job_type="m0_output_probe", request_hash="d" * 64, idempotency_key=None
        )
        output_spec = DockerJobSpec(
            image=digest,
            workspace=workspace,
            command="python",
            args=[
                "-c",
                "import time\nwhile True:\n print('x' * 1024, flush=True)\n time.sleep(0.02)",
            ],
            limits=RunnerLimits(
                timeout_seconds=15,
                output_bytes=2_048,
                memory_mb=128,
                cpu_count=0.5,
                pids_limit=32,
                tmpfs_mb=16,
            ),
        )
        worker.start(output_job["id"], output_spec)
        output_limited = wait_for_job_status(store, output_job["id"], {"failed", "cleanup_required"})
        if (
            output_limited["status"] != "failed"
            or output_limited["error_code"] != "RUNNER_OUTPUT_LIMIT"
        ):
            raise RuntimeError(f"Unexpected output-limit result: {output_limited}")
        wait_until_removed(f"academy-job-{output_job['id']}")

        return {
            "image": digest,
            "job_to_container_label": "passed",
            "graceful_cancel": cancelled["status"],
            "restart_reconciliation": "passed",
            "residual_cleanup": reconciled["events"][-1]["data"]["containers_removed"],
            "timeout_enforcement": timed_out["error_code"],
            "output_enforcement": output_limited["error_code"],
        }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default="python:3.12-slim")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.image), ensure_ascii=False, indent=2))
        return 0
    except (AssertionError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"M0 Docker Job harness failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

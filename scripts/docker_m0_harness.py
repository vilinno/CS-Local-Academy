from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "academy-core"))

from academy_core.runner import RunnerLimits, build_run_command  # noqa: E402


PROBE_MARKER = "academy-m0-docker-probe-ready"
PROBE_PROGRAM = f"""
import os
import pathlib
import socket
import time

assert os.getuid() == 1000
pathlib.Path("/workspace/probe.txt").write_text("ok", encoding="utf-8")
probe = socket.socket()
probe.settimeout(1)
assert probe.connect_ex(("1.1.1.1", 53)) != 0
print("{PROBE_MARKER}", flush=True)
time.sleep(300)
""".strip()


def run_docker(args: list[str], *, timeout: int = 30, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["docker", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        message = detail[-1] if detail else f"exit code {result.returncode}"
        raise RuntimeError(f"Docker command failed: {message}")
    return result


def resolve_local_digest(image: str) -> str:
    if "@sha256:" in image:
        run_docker(["image", "inspect", image])
        return image
    result = run_docker(["image", "inspect", image, "--format", "{{json .RepoDigests}}"])
    digests = json.loads(result.stdout)
    if not isinstance(digests, list) or not digests:
        raise RuntimeError("The M0 probe image has no local repository digest")
    repository = image.split(":", 1)[0]
    matching = [value for value in digests if isinstance(value, str) and value.startswith(f"{repository}@sha256:")]
    if not matching:
        raise RuntimeError("The M0 probe image has no matching local digest")
    return matching[0]


def wait_for_probe(container_name: str) -> None:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        logs = run_docker(["logs", container_name], check=False)
        if PROBE_MARKER in logs.stdout:
            return
        state = run_docker(["inspect", container_name, "--format", "{{.State.Status}}"], check=False)
        if state.returncode != 0 or state.stdout.strip() == "exited":
            raise RuntimeError("M0 Docker probe exited before becoming ready")
        time.sleep(0.5)
    raise RuntimeError("M0 Docker probe did not become ready")


def inspect_container(container_name: str) -> dict[str, Any]:
    result = run_docker(["inspect", container_name])
    document = json.loads(result.stdout)
    if not isinstance(document, list) or len(document) != 1:
        raise RuntimeError("Unexpected Docker inspect response")
    return document[0]


def assert_restrictions(document: dict[str, Any], *, job_id: str) -> None:
    host = document["HostConfig"]
    config = document["Config"]
    assert host["NetworkMode"] == "none"
    assert host["Privileged"] is False
    assert host["ReadonlyRootfs"] is True
    assert "ALL" in (host.get("CapDrop") or [])
    assert any(value.startswith("no-new-privileges") for value in (host.get("SecurityOpt") or []))
    assert host["Memory"] == 128 * 1024 * 1024
    assert host["NanoCpus"] == 500_000_000
    assert host["PidsLimit"] == 32
    assert host.get("Tmpfs", {}).get("/tmp") == "rw,noexec,nosuid,size=16m"
    assert config["User"] == "1000:1000"
    assert config["Labels"]["academy.job_id"] == job_id

    bind_mounts = [mount for mount in document.get("Mounts", []) if mount.get("Type") == "bind"]
    assert len(bind_mounts) == 1
    assert bind_mounts[0]["Destination"] == "/workspace"
    assert bind_mounts[0]["RW"] is True
    assert all(mount.get("Destination") != "/var/run/docker.sock" for mount in document.get("Mounts", []))


def wait_until_removed(container_name: str) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        result = run_docker(["inspect", container_name], check=False)
        if result.returncode != 0:
            return
        time.sleep(0.25)
    raise RuntimeError("Container remained after cleanup")


def build_probe_command(
    *,
    image: str,
    workspace: Path,
    container_name: str,
    job_id: str,
) -> list[str]:
    command = build_run_command(
        image=image,
        workspace=workspace,
        command="python",
        args=["-c", PROBE_PROGRAM],
        limits=RunnerLimits(memory_mb=128, cpu_count=0.5, pids_limit=32, tmpfs_mb=16),
    )
    image_index = command.index(image)
    command[2:image_index] = [
        "--detach",
        f"--name={container_name}",
        f"--label=academy.job_id={job_id}",
        "--label=academy.workspace_id=m0-probe",
        "--label=academy.package_hash=m0-probe",
        *command[2:image_index],
    ]
    return command


def cleanup_by_job_label(job_id: str) -> int:
    result = run_docker(["ps", "-aq", "--filter", f"label=academy.job_id={job_id}"])
    container_ids = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    for container_id in container_ids:
        run_docker(["rm", "-f", container_id])
    return len(container_ids)


def verify(image: str) -> dict[str, Any]:
    digest = resolve_local_digest(image)
    data_dir = ROOT / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    run_id = uuid.uuid4().hex[:12]
    graceful_name = f"academy-m0-graceful-{run_id}"
    residual_name = f"academy-m0-residual-{run_id}"
    graceful_job = f"m0-graceful-{run_id}"
    residual_job = f"m0-residual-{run_id}"

    with tempfile.TemporaryDirectory(prefix="docker-m0-", dir=data_dir) as temporary:
        workspace = Path(temporary).resolve()
        try:
            graceful = build_probe_command(
                image=digest,
                workspace=workspace,
                container_name=graceful_name,
                job_id=graceful_job,
            )
            subprocess.run(graceful, capture_output=True, text=True, timeout=30, check=True)
            wait_for_probe(graceful_name)
            assert_restrictions(inspect_container(graceful_name), job_id=graceful_job)
            assert (workspace / "probe.txt").read_text(encoding="utf-8") == "ok"
            run_docker(["stop", "--time=1", graceful_name], timeout=15)
            wait_until_removed(graceful_name)

            residual = build_probe_command(
                image=digest,
                workspace=workspace,
                container_name=residual_name,
                job_id=residual_job,
            )
            subprocess.run(residual, capture_output=True, text=True, timeout=30, check=True)
            wait_for_probe(residual_name)
            cleaned = cleanup_by_job_label(residual_job)
            if cleaned != 1:
                raise RuntimeError(f"Expected one residual container, cleaned {cleaned}")
            wait_until_removed(residual_name)
        finally:
            run_docker(["rm", "-f", graceful_name, residual_name], check=False)

    return {
        "image": digest,
        "network": "none",
        "non_root_user": "1000:1000",
        "privileged": False,
        "read_only_rootfs": True,
        "docker_socket": False,
        "memory_mb": 128,
        "cpu_count": 0.5,
        "pids_limit": 32,
        "tmpfs_mb": 16,
        "graceful_cancel_cleanup": "passed",
        "label_reconciliation_cleanup": "passed",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default="python:3.12-slim")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.image), ensure_ascii=False, indent=2))
        return 0
    except (AssertionError, json.JSONDecodeError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"M0 Docker harness failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

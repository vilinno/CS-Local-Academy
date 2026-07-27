from __future__ import annotations

import math
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RunnerLimits:
    timeout_seconds: int = 30
    memory_mb: int = 512
    cpu_count: float = 1.0
    pids_limit: int = 128
    tmpfs_mb: int = 64
    output_bytes: int = 1_048_576


@dataclass(frozen=True)
class DockerPolicy:
    network: bool = False
    privileged: bool = False
    read_only_rootfs: bool = True
    non_root_user: str = "1000:1000"
    drop_all_capabilities: bool = True
    docker_socket: bool = False


_SAFE_JOB_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    result = subprocess.run(
        ["docker", "info", "--format", "{{.ServerVersion}}"],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    return result.returncode == 0 and bool(result.stdout.strip())


def validate_policy(policy: DockerPolicy) -> None:
    if policy.network or policy.privileged or not policy.read_only_rootfs:
        raise ValueError("M0 default Docker policy violation")
    user = policy.non_root_user.strip().lower()
    user_id = user.split(":", 1)[0]
    if (
        policy.docker_socket
        or not policy.drop_all_capabilities
        or not user
        or user_id in {"0", "root"}
    ):
        raise ValueError("M0 Docker capability policy violation")


def build_run_command(
    *,
    image: str,
    workspace: Path,
    command: str,
    args: list[str],
    limits: RunnerLimits = RunnerLimits(),
    policy: DockerPolicy = DockerPolicy(),
) -> list[str]:
    validate_policy(policy)
    if not image or ("@sha256:" not in image and not image.startswith("sha256:")):
        raise ValueError("runner images must use a digest")
    if not workspace.is_absolute():
        raise ValueError("workspace must be resolved by the core")
    if (
        limits.timeout_seconds <= 0
        or limits.memory_mb <= 0
        or limits.cpu_count <= 0
        or limits.pids_limit <= 0
        or limits.tmpfs_mb <= 0
        or limits.output_bytes <= 0
    ):
        raise ValueError("runner limits must be positive")
    log_size_kib = max(1, math.ceil(limits.output_bytes / 1024))
    return [
        "docker",
        "run",
        "--rm",
        "--log-driver=local",
        f"--log-opt=max-size={log_size_kib}k",
        "--log-opt=max-file=1",
        "--log-opt=compress=false",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        f"--user={policy.non_root_user}",
        f"--memory={limits.memory_mb}m",
        f"--cpus={limits.cpu_count}",
        f"--pids-limit={limits.pids_limit}",
        f"--tmpfs=/tmp:rw,noexec,nosuid,size={limits.tmpfs_mb}m",
        "--env=HOME=/tmp",
        "--env=JUPYTER_RUNTIME_DIR=/tmp/jupyter-runtime",
        "--env=PYTHONDONTWRITEBYTECODE=1",
        f"--mount=type=bind,src={workspace},dst=/workspace",
        image,
        command,
        *args,
    ]


def job_container_name(job_id: str) -> str:
    if not _SAFE_JOB_ID.fullmatch(job_id):
        raise ValueError("job id cannot be used as a Docker name")
    return f"academy-job-{job_id}"


def build_detached_run_command(
    *,
    image: str,
    workspace: Path,
    command: str,
    args: list[str],
    job_id: str,
    limits: RunnerLimits = RunnerLimits(),
    policy: DockerPolicy = DockerPolicy(),
) -> list[str]:
    """Build the M0 worker command with a restart-reconcilable job label."""
    base = build_run_command(
        image=image,
        workspace=workspace,
        command=command,
        args=args,
        limits=limits,
        policy=policy,
    )
    name = job_container_name(job_id)
    return [
        *base[:2],
        "--detach",
        f"--name={name}",
        f"--label=academy.job_id={job_id}",
        f"--label=academy.timeout_seconds={limits.timeout_seconds}",
        f"--label=academy.output_bytes={limits.output_bytes}",
        *base[2:],
    ]

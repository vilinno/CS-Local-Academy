from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run(label: str, command: list[str], *, cwd: Path = ROOT) -> dict:
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)
    return {
        "label": label,
        "command": command,
        "returncode": result.returncode,
        "stdout_tail": result.stdout[-2000:],
        "stderr_tail": result.stderr[-2000:],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict", action="store_true", help="Docker daemon 不可用时失败")
    args = parser.parse_args()
    evidence = {
        "toolchain": {
            "python": sys.version.split()[0],
            "node": shutil.which("node"),
            "cargo": shutil.which("cargo"),
            "docker": shutil.which("docker"),
        },
        "checks": [],
    }
    evidence["checks"].append(run("python-tests", [sys.executable, "-m", "pytest", "-q"]))
    evidence["checks"].append(run("contract-generation", [sys.executable, "scripts/generate_contracts.py"]))
    docker_check = run("docker-daemon", ["docker", "info", "--format", "{{.ServerVersion}}"])
    evidence["checks"].append(docker_check)
    if docker_check["returncode"] == 0:
        evidence["checks"].append(
            run("docker-security-harness", [sys.executable, "scripts/docker_m0_harness.py"])
        )
        evidence["checks"].append(
            run("docker-job-harness", [sys.executable, "scripts/docker_job_m0_harness.py"])
        )
    print(json.dumps(evidence, ensure_ascii=False, indent=2))
    failed = [check for check in evidence["checks"] if check["returncode"] != 0]
    if failed:
        only_docker_failed = len(failed) == 1 and failed[0]["label"] == "docker-daemon"
        if only_docker_failed:
            return 2 if args.strict else 0
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

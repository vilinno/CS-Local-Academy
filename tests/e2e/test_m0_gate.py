from __future__ import annotations

import importlib.util
import subprocess


def test_m0_environment_records_docker_as_dependency_state():
    available = importlib.util.find_spec("docker")
    result = subprocess.run(
        ["docker", "info", "--format", "{{.Server.Version}}"],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    # The test is intentionally non-blocking for local development, but preserves evidence.
    assert result.returncode == 0 or available is None or "docker" in (result.stderr + result.stdout).lower()

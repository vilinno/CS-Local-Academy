from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "academy-core"))

from academy_core.config import Settings  # noqa: E402
from academy_core.main import create_app  # noqa: E402
from scripts.course_cli import pack  # noqa: E402


def wait_for_run(
    client: TestClient,
    headers: dict[str, str],
    run_id: str,
    timeout: float = 30,
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/test-runs/{run_id}", headers=headers)
        response.raise_for_status()
        run = response.json()
        if run["status"] not in {"queued", "running"}:
            return run
        time.sleep(0.05)
    raise TimeoutError(f"course U0 run {run_id} did not finish")


def start_test(
    client: TestClient,
    headers: dict[str, str],
    workspace_id: str,
    snapshot_id: str,
    key: str,
) -> dict:
    response = client.post(
        f"/api/v1/lab-workspaces/{workspace_id}/test-run-jobs",
        headers={**headers, "Idempotency-Key": key},
        json={
            "snapshot_id": snapshot_id,
            "reflection": "先记录解释器版本，再用公开测试验证 ready 判断是否与事实一致。",
        },
    )
    response.raise_for_status()
    return response.json()


def verify() -> dict[str, object]:
    if shutil.which("docker") is None:
        raise RuntimeError("docker command unavailable")
    sample = ROOT / "courses" / "cs106a-local-sample"
    with tempfile.TemporaryDirectory(prefix="academy-course-u0-") as temporary:
        temporary_path = Path(temporary)
        archive = temporary_path / "u0.academy-course"
        pack(sample, archive, learning_gate=True)
        app = create_app(
            Settings.from_env(
                data_dir=temporary_path / "data",
                test_mode=True,
            )
        )
        with TestClient(app) as client:
            ui_headers = {"Authorization": f"Bearer {app.state.settings.ui_token}"}
            core_headers = {"Authorization": f"Bearer {app.state.settings.core_token}"}
            handle = client.post(
                "/bridge/v1/file-handles",
                headers=core_headers,
                json={
                    "category": "course_package",
                    "display_name": archive.name,
                    "source_path": str(archive),
                },
            )
            handle.raise_for_status()
            record = client.post(
                "/api/v1/course-packages/import-jobs",
                headers=ui_headers,
                json={"file_handle_id": handle.json()["file_handle_id"]},
            ).json()["package_record"]
            trusted = client.post(
                f"/api/v1/course-packages/{record['id']}/trust-decisions",
                headers=ui_headers,
                json={
                    "source_reviewed": True,
                    "licenses_reviewed": True,
                    "dockerfile_reviewed": True,
                    "remote_inputs_reviewed": True,
                    "reason": "U0 Docker 纵向验证",
                },
            )
            trusted.raise_for_status()
            executable = client.post(
                f"/api/v1/course-packages/{record['id']}/execution-authorizations",
                headers=ui_headers,
            )
            executable.raise_for_status()
            definitions = client.get("/api/v1/lab-definitions", headers=ui_headers).json()[
                "items"
            ]
            definition = next(
                item
                for item in definitions
                if item["course_id"] == record["id"]
            )
            workspace = client.post(
                f"/api/v1/lab-definitions/{definition['id']}/workspaces",
                headers=ui_headers,
            ).json()
            workspace_path = app.state.runtime.labs.resolve_workspace_path(workspace["id"])
            if (workspace_path / "tests").exists():
                raise RuntimeError("course tests leaked into the learner workspace")

            starter_snapshot = client.post(
                f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
                headers=ui_headers,
            ).json()
            starter_run = wait_for_run(
                client,
                ui_headers,
                start_test(
                    client,
                    ui_headers,
                    workspace["id"],
                    starter_snapshot["id"],
                    "u0-starter-fails",
                )["id"],
            )
            if starter_run["score"] != 0 or starter_run["max_score"] != 1:
                raise RuntimeError(f"U0 starter unexpectedly passed: {starter_run}")

            (workspace_path / "diagnose.py").write_text(
                "import sys\n\n"
                "def build_environment_report():\n"
                "    return {\n"
                "        'python_major': sys.version_info.major,\n"
                "        'python_minor': sys.version_info.minor,\n"
                "        'ready': sys.version_info >= (3, 12),\n"
                "    }\n",
                encoding="utf-8",
                newline="\n",
            )
            reference_snapshot = client.post(
                f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
                headers=ui_headers,
            ).json()
            reference_run = wait_for_run(
                client,
                ui_headers,
                start_test(
                    client,
                    ui_headers,
                    workspace["id"],
                    reference_snapshot["id"],
                    "u0-reference-passes",
                )["id"],
            )
            if reference_run["score"] != 1 or reference_run["max_score"] != 1:
                raise RuntimeError(f"U0 reference did not pass: {reference_run}")
            cases = client.get(
                f"/api/v1/test-runs/{reference_run['id']}/cases",
                headers=ui_headers,
            ).json()["items"]
            if cases != [
                {
                    "public_id": "visible-suite",
                    "visibility": "public",
                    "status": "passed",
                    "points": 1,
                    "max_points": 1,
                    "message": "课程包公开测试全部通过。",
                }
            ]:
                raise RuntimeError(f"unexpected public cases: {cases}")
            return {
                "package_version": record["package_version"],
                "starter_score": starter_run["score"],
                "reference_score": reference_run["score"],
                "workspace_tests_exposed": False,
                "runner_image_digest": reference_run["runner_image_digest"],
            }


if __name__ == "__main__":
    print(verify())

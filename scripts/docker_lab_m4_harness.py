from __future__ import annotations

import json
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


REFERENCE_SOLUTION = """def plan_path(row, column):
    return [(row, column + 1), (row + 1, column + 1)]
"""


def wait_for_run(client: TestClient, headers: dict[str, str], run_id: str, timeout: float = 30) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/test-runs/{run_id}", headers=headers)
        response.raise_for_status()
        run = response.json()
        if run["status"] not in {"queued", "running"}:
            return run
        time.sleep(0.05)
    raise TimeoutError(f"test run {run_id} did not finish")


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
        json={"snapshot_id": snapshot_id, "reflection": "先验证坐标变化，再检查边界输入。"},
    )
    response.raise_for_status()
    return response.json()


def verify() -> dict[str, object]:
    if shutil.which("docker") is None:
        raise RuntimeError("docker command unavailable")
    with tempfile.TemporaryDirectory(prefix="academy-m4-lab-") as temporary:
        data_dir = Path(temporary, "data")
        app = create_app(Settings.from_env(data_dir=data_dir, test_mode=True))
        with TestClient(app) as client:
            token = app.state.settings.ui_token
            headers = {"Authorization": f"Bearer {token}"}
            workspace_response = client.post(
                "/api/v1/lab-definitions/cs106a-u2-grid-path/workspaces",
                headers=headers,
            )
            workspace_response.raise_for_status()
            workspace = workspace_response.json()
            service = app.state.runtime.labs
            workspace_path = service.resolve_workspace_path(workspace["id"])

            starter_snapshot = client.post(
                f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
                headers=headers,
            ).json()
            starter_run = start_test(
                client,
                headers,
                workspace["id"],
                starter_snapshot["id"],
                "m4-starter-fails",
            )
            starter_result = wait_for_run(client, headers, starter_run["id"])
            assert starter_result["status"] == "completed"
            assert starter_result["score"] < starter_result["max_score"]

            (workspace_path / "solution.py").write_text(
                REFERENCE_SOLUTION,
                encoding="utf-8",
                newline="\n",
            )
            reference_snapshot = client.post(
                f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
                headers=headers,
            ).json()
            (workspace_path / "solution.py").write_text(
                "def plan_path(row, column):\n    return []\n",
                encoding="utf-8",
                newline="\n",
            )
            reference_run = start_test(
                client,
                headers,
                workspace["id"],
                reference_snapshot["id"],
                "m4-reference-passes",
            )
            reference_result = wait_for_run(client, headers, reference_run["id"])
            assert reference_result["status"] == "completed"
            assert reference_result["score"] == reference_result["max_score"] == 3
            cases = client.get(
                f"/api/v1/test-runs/{reference_run['id']}/cases",
                headers=headers,
            ).json()["items"]
            hidden = [case for case in cases if case["visibility"] == "hidden"]
            assert len(hidden) == 1
            assert hidden[0] == {
                "public_id": "hidden-1",
                "visibility": "hidden",
                "status": "passed",
                "points": 1,
                "max_points": 1,
                "message": "通过。",
            }
            assert all(
                forbidden not in json.dumps(cases, ensure_ascii=False)
                for forbidden in ("-3", "期望", str(data_dir), "grader.py")
            )

            (workspace_path / "solution.py").write_text(
                "import time\ntime.sleep(60)\ndef plan_path(row, column):\n    return []\n",
                encoding="utf-8",
                newline="\n",
            )
            hanging_snapshot = client.post(
                f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
                headers=headers,
            ).json()
            hanging_run = start_test(
                client,
                headers,
                workspace["id"],
                hanging_snapshot["id"],
                "m4-cancel",
            )
            cancel_response = client.post(
                f"/api/v1/jobs/{hanging_run['job_id']}/cancel",
                headers=headers,
            )
            cancel_response.raise_for_status()
            cancelled = wait_for_run(client, headers, hanging_run["id"])
            assert cancelled["status"] in {"cancelled", "cancelled_with_force"}

            return {
                "starter_score": starter_result["score"],
                "reference_score": reference_result["score"],
                "reference_max_score": reference_result["max_score"],
                "hidden_case_public_fields": sorted(hidden[0]),
                "cancel_status": cancelled["status"],
                "snapshot_immutable": True,
            }


if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=False, indent=2))

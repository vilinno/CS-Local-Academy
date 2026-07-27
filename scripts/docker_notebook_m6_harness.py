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


def wait_for_run(
    client: TestClient,
    headers: dict[str, str],
    run_id: str,
    timeout: float = 45,
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/test-runs/{run_id}", headers=headers)
        response.raise_for_status()
        run = response.json()
        if run["status"] not in {"queued", "running"}:
            return run
        time.sleep(0.05)
    raise TimeoutError(f"notebook run {run_id} did not finish")


def verify() -> dict[str, object]:
    if shutil.which("docker") is None:
        raise RuntimeError("docker command unavailable")
    with tempfile.TemporaryDirectory(prefix="academy-m6-notebook-") as temporary:
        app = create_app(
            Settings.from_env(data_dir=Path(temporary, "data"), test_mode=True)
        )
        with TestClient(app) as client:
            headers = {"Authorization": f"Bearer {app.state.settings.ui_token}"}
            workspace = client.post(
                "/api/v1/lab-definitions/cs106a-u3-notebook-basics/workspaces",
                headers=headers,
            ).json()
            service = app.state.runtime.labs
            notebook_path = (
                service.resolve_workspace_path(workspace["id"]) / "analysis.ipynb"
            )
            notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
            notebook["cells"][1]["outputs"] = [
                {
                    "output_type": "display_data",
                    "data": {"text/html": "<script>alert('old')</script>"},
                    "metadata": {},
                }
            ]
            notebook["cells"].append(
                {
                    "cell_type": "code",
                    "execution_count": None,
                    "metadata": {},
                    "outputs": [],
                    "source": [
                        "from IPython.display import HTML, Javascript, SVG, display\n",
                        "display(HTML('<script>alert(1)</script>'))\n",
                        "display(Javascript('alert(2)'))\n",
                        "display(SVG(\"<svg onload='alert(3)'></svg>\"))\n",
                        "print('safe-text')",
                    ],
                }
            )
            notebook_path.write_text(
                json.dumps(notebook, ensure_ascii=False),
                encoding="utf-8",
            )
            snapshot = client.post(
                f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
                headers=headers,
            ).json()
            normalized = json.loads(
                (
                    service.snapshots_dir / snapshot["id"] / "analysis.ipynb"
                ).read_text(encoding="utf-8")
            )
            assert normalized["cells"][1]["outputs"] == []

            started = client.post(
                f"/api/v1/lab-workspaces/{workspace['id']}/test-run-jobs",
                headers={**headers, "Idempotency-Key": "m6-notebook-real"},
                json={
                    "snapshot_id": snapshot["id"],
                    "reflection": "先确认从头执行，再检查主动内容输出被清洗。",
                },
            )
            started.raise_for_status()
            run = wait_for_run(client, headers, started.json()["id"])
            assert run["status"] == "completed", run
            assert run["score"] == run["max_score"] == 1
            output_response = client.get(
                f"/api/v1/test-runs/{run['id']}/notebook-output",
                headers=headers,
            )
            output_response.raise_for_status()
            output = output_response.json()
            serialized = json.dumps(output, ensure_ascii=False)
            assert "safe-text" in serialized
            assert "<script>" not in serialized
            assert "alert(" not in serialized
            assert {
                "text/html",
                "application/javascript",
                "image/svg+xml",
            }.issubset(set(output["blocked_mime_types"]))
            return {
                "run_status": run["status"],
                "score": run["score"],
                "old_output_cleared": True,
                "safe_text_visible": True,
                "blocked_mime_types": output["blocked_mime_types"],
                "image_reference": service._notebook_image_digest,
            }


if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=False, indent=2))

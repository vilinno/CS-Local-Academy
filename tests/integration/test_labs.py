from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from sqlalchemy import text

from academy_core.learning import now_utc
from academy_core.storage.runtime import utc_now


def ui_headers(tokens, *, idempotency_key: str | None = None):
    headers = {"Authorization": f"Bearer {tokens[0]}"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return headers


class CompletingWorker:
    def __init__(self, store, result: dict, executed_notebook: dict | None = None):
        self.store = store
        self.result = result
        self.executed_notebook = executed_notebook

    def start(self, job_id, spec):
        Path(spec.workspace, "result.json").write_text(
            json.dumps(self.result, ensure_ascii=False),
            encoding="utf-8",
        )
        if self.executed_notebook is not None:
            Path(spec.workspace, "executed.ipynb").write_text(
                json.dumps(self.executed_notebook, ensure_ascii=False),
                encoding="utf-8",
            )
        self.store.update_job(
            job_id,
            status="completed",
            progress=100,
            started_at=utc_now(),
            finished_at=utc_now(),
        )
        self.store.append_event(job_id, "completed", {"status": "completed", "progress": 100})
        return self.store.get_job(job_id)


def create_workspace(client, tokens):
    response = client.post(
        "/api/v1/lab-definitions/cs106a-u2-grid-path/workspaces",
        headers=ui_headers(tokens),
    )
    assert response.status_code == 200
    return response.json()


def wait_for_run(client, tokens, run_id: str):
    for _ in range(100):
        run = client.get(
            f"/api/v1/test-runs/{run_id}",
            headers=ui_headers(tokens),
        ).json()
        if run["status"] not in {"queued", "running"}:
            return run
        time.sleep(0.01)
    raise AssertionError("test run did not become terminal")


def test_workspace_and_snapshot_are_opaque_and_immutable(client, app, tokens):
    workspace = create_workspace(client, tokens)
    assert "path" not in workspace
    assert workspace["editable_files"] == ["solution.py"]

    service = app.state.runtime.labs
    workspace_path = service.resolve_workspace_path(workspace["id"])
    first_source = "def plan_path(row, column):\n    return [(row, column + 1)]\n"
    second_source = "def plan_path(row, column):\n    return [(row, column + 2)]\n"
    (workspace_path / "solution.py").write_text(first_source, encoding="utf-8")
    first = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
        headers=ui_headers(tokens),
    )
    assert first.status_code == 200
    first_snapshot = first.json()
    assert "path" not in first_snapshot

    (workspace_path / "solution.py").write_text(second_source, encoding="utf-8")
    second = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
        headers=ui_headers(tokens),
    ).json()
    assert second["manifest_hash"] != first_snapshot["manifest_hash"]
    assert (
        service.snapshots_dir / first_snapshot["id"] / "solution.py"
    ).read_text(encoding="utf-8") == first_source

    listed = client.get(
        f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
        headers=ui_headers(tokens),
    ).json()["items"]
    assert {item["id"] for item in listed} == {first_snapshot["id"], second["id"]}
    assert all("path" not in item for item in listed)


def test_test_run_requires_reflection_and_docker_does_not_block_other_learning(
    client,
    app,
    tokens,
    monkeypatch,
):
    workspace = create_workspace(client, tokens)
    snapshot = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
        headers=ui_headers(tokens),
    ).json()
    missing_reflection = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/test-run-jobs",
        headers=ui_headers(tokens),
        json={"snapshot_id": snapshot["id"], "reflection": ""},
    )
    assert missing_reflection.status_code == 409

    monkeypatch.setattr("academy_core.labs.docker_available", lambda: False)
    unavailable = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/test-run-jobs",
        headers=ui_headers(tokens),
        json={"snapshot_id": snapshot["id"], "reflection": "我先验证坐标变化顺序。"},
    )
    assert unavailable.status_code == 503
    assert unavailable.json()["error"]["code"] == "RUNNER_UNAVAILABLE"
    assert client.get("/api/v1/today/brief", headers=ui_headers(tokens)).status_code == 200


def test_public_result_hides_private_case_details_and_records_evidence(
    client,
    app,
    tokens,
    monkeypatch,
):
    workspace = create_workspace(client, tokens)
    snapshot = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
        headers=ui_headers(tokens),
    ).json()
    service = app.state.runtime.labs
    service.worker = CompletingWorker(
        service.store,
        {
            "score": 2,
            "max_score": 2,
            "summary": "untrusted",
            "cases": [
                {
                    "public_id": "public-origin",
                    "visibility": "public",
                    "status": "passed",
                    "points": 1,
                    "max_points": 1,
                    "message": "通过。",
                },
                {
                    "public_id": "hidden-1",
                    "visibility": "hidden",
                    "status": "passed",
                    "points": 1,
                    "max_points": 1,
                    "message": "秘密输入=(-3,8)，期望=[[-3,9],[-2,9]]，路径=C:\\private",
                },
            ],
        },
    )
    service._image_digest = "python@sha256:" + "a" * 64
    monkeypatch.setattr("academy_core.labs.docker_available", lambda: True)

    created = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/test-run-jobs",
        headers=ui_headers(tokens, idempotency_key="lab-run-once"),
        json={"snapshot_id": snapshot["id"], "reflection": "我检查了先向东再向南的不变量。"},
    )
    assert created.status_code == 200
    run = wait_for_run(client, tokens, created.json()["id"])
    assert run["status"] == "completed"
    assert run["score"] == run["max_score"] == 2
    assert "reflection" not in run

    cases = client.get(
        f"/api/v1/test-runs/{run['id']}/cases",
        headers=ui_headers(tokens),
    ).json()["items"]
    hidden = next(item for item in cases if item["visibility"] == "hidden")
    assert hidden["message"] == "通过。"
    serialized = json.dumps(cases, ensure_ascii=False)
    assert "秘密输入" not in serialized
    assert "C:\\private" not in serialized
    with service.engine.connect() as connection:
        evidence_count = connection.execute(
            text(
                """
                SELECT COUNT(*) FROM mastery_evidence
                WHERE evidence_type = 'lab_test'
                """
            )
        ).scalar_one()
        lab_task_status = connection.execute(
            text("SELECT status FROM learning_tasks WHERE id = 'starter-lab'")
        ).scalar_one()
    assert evidence_count == 1
    assert lab_task_status == "completed"


def test_invalid_result_bundle_fails_closed(client, app, tokens):
    workspace = create_workspace(client, tokens)
    snapshot = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
        headers=ui_headers(tokens),
    ).json()
    service = app.state.runtime.labs
    run_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    run_dir = service.jobs_dir / job_id
    run_dir.mkdir()
    (run_dir / "result.json").write_text('{"score":99,"cases":[]}', encoding="utf-8")
    with service.engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO test_runs
                (id, workspace_id, snapshot_id, job_id, kind, status, reflection,
                 public_summary_json, created_at)
                VALUES (:id, :workspace_id, :snapshot_id, :job_id, 'test', 'running',
                        '独立分析', '{}', :now)
                """
            ),
            {
                "id": run_id,
                "workspace_id": workspace["id"],
                "snapshot_id": snapshot["id"],
                "job_id": job_id,
                "now": now_utc(),
            },
        )
    service._persist_result(run_id, workspace["id"], run_dir)
    run = client.get(
        f"/api/v1/test-runs/{run_id}",
        headers=ui_headers(tokens),
    ).json()
    assert run["status"] == "failed"
    assert run["error_code"] == "RESULT_BUNDLE_INVALID"


def test_notebook_workspace_snapshot_and_public_output_are_sanitized(
    client,
    app,
    tokens,
    monkeypatch,
):
    workspace = client.post(
        "/api/v1/lab-definitions/cs106a-u3-notebook-basics/workspaces",
        headers=ui_headers(tokens),
    ).json()
    assert workspace["runner_type"] == "notebook"
    assert workspace["editable_files"] == ["analysis.ipynb"]
    service = app.state.runtime.labs
    workspace_path = service.resolve_workspace_path(workspace["id"])
    notebook_path = workspace_path / "analysis.ipynb"
    notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
    notebook["cells"][1]["execution_count"] = 7
    notebook["cells"][1]["outputs"] = [
        {
            "output_type": "display_data",
            "data": {"text/html": "<script>alert(1)</script>"},
            "metadata": {},
        }
    ]
    notebook_path.write_text(json.dumps(notebook), encoding="utf-8")
    snapshot = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
        headers=ui_headers(tokens),
    ).json()
    snapshot_document = json.loads(
        (service.snapshots_dir / snapshot["id"] / "analysis.ipynb").read_text(
            encoding="utf-8"
        )
    )
    assert snapshot_document["cells"][1]["outputs"] == []
    assert snapshot_document["cells"][1]["execution_count"] is None

    executed = json.loads(json.dumps(snapshot_document))
    executed["cells"][1]["execution_count"] = 1
    executed["cells"][1]["outputs"] = [
        {
            "output_type": "display_data",
            "data": {
                "text/plain": "[1, 4, 9, 16]",
                "text/html": "<script>alert(2)</script>",
                "application/javascript": "alert(3)",
                "image/svg+xml": "<svg onload='alert(4)'/>",
            },
            "metadata": {},
        }
    ]
    service.worker = CompletingWorker(
        service.store,
        {
            "score": 1,
            "max_score": 1,
            "summary": "untrusted",
            "cases": [
                {
                    "public_id": "notebook-execution",
                    "visibility": "public",
                    "status": "passed",
                    "points": 1,
                    "max_points": 1,
                    "message": "全部 cell 已执行。",
                }
            ],
        },
        executed,
    )
    service._notebook_image_digest = "sha256:" + "b" * 64
    monkeypatch.setattr("academy_core.labs.docker_available", lambda: True)
    started = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/test-run-jobs",
        headers=ui_headers(tokens, idempotency_key="notebook-run-once"),
        json={
            "snapshot_id": snapshot["id"],
            "reflection": "先检查从头执行，再检查公开输出清洗。",
        },
    )
    assert started.status_code == 200
    run = wait_for_run(client, tokens, started.json()["id"])
    assert run["status"] == "completed"
    public_output = client.get(
        f"/api/v1/test-runs/{run['id']}/notebook-output",
        headers=ui_headers(tokens),
    ).json()
    assert public_output["cells"][1]["outputs"] == [
        {"mime_type": "text/plain", "text": "[1, 4, 9, 16]"}
    ]
    serialized = json.dumps(public_output)
    assert "<script>" not in serialized
    assert "alert(" not in serialized
    assert "image/svg+xml" in public_output["blocked_mime_types"]
    with service.engine.connect() as connection:
        notebook_evidence = connection.execute(
            text(
                "SELECT payload_json FROM mastery_evidence "
                "WHERE evidence_type = 'notebook_execution'"
            )
        ).scalar_one()
        starter_lab_status = connection.execute(
            text("SELECT status FROM learning_tasks WHERE id = 'starter-lab'")
        ).scalar_one()
    evidence_payload = json.loads(notebook_evidence)
    assert evidence_payload["public_output_sanitized"] is True
    assert evidence_payload["runner_image_digest"] == "sha256:" + "b" * 64
    assert starter_lab_status == "pending"

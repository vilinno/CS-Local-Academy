from __future__ import annotations

import json
import uuid

from sqlalchemy import text

from academy_core.learning import now_utc


def ui_headers(tokens):
    return {"Authorization": f"Bearer {tokens[0]}"}


def prepare_failed_run(client, app, tokens):
    headers = ui_headers(tokens)
    workspace = client.post(
        "/api/v1/lab-definitions/cs106a-u2-grid-path/workspaces",
        headers=headers,
    ).json()
    snapshot = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
        headers=headers,
    ).json()
    run_id = str(uuid.uuid4())
    service = app.state.runtime.labs
    with service.engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO test_runs
                (id, workspace_id, snapshot_id, job_id, kind, status, score, max_score,
                 reflection, public_summary_json, created_at, started_at, finished_at)
                VALUES (:id, :workspace_id, :snapshot_id, :job_id, 'test', 'completed',
                        0, 2, '先独立分析', :summary, :now, :now, :now)
                """
            ),
            {
                "id": run_id,
                "workspace_id": workspace["id"],
                "snapshot_id": snapshot["id"],
                "job_id": str(uuid.uuid4()),
                "summary": json.dumps({"passed": False, "message": "仍有用例需要修正。"}),
                "now": now_utc(),
            },
        )
        connection.execute(
            text(
                """
                INSERT INTO test_run_cases
                (id, test_run_id, public_id, visibility, status, points, max_points, message)
                VALUES (:id, :run_id, 'public-origin', 'public', 'failed', 0, 1,
                        '公开用例未通过。')
                """
            ),
            {"id": str(uuid.uuid4()), "run_id": run_id},
        )
        connection.execute(
            text(
                """
                INSERT INTO test_run_cases
                (id, test_run_id, public_id, visibility, status, points, max_points, message)
                VALUES (:id, :run_id, 'hidden-1', 'hidden', 'failed', 0, 1,
                        '隐藏秘密输入不应进入上下文。')
                """
            ),
            {"id": str(uuid.uuid4()), "run_id": run_id},
        )
    return workspace, snapshot, run_id


def preview_payload(run_id: str):
    return {
        "test_run_id": run_id,
        "expected": "返回两个按顺序变化的坐标。",
        "actual": "公开测试显示移动后的坐标不正确。",
        "attempted": "我分别检查了行和列的变化。",
        "error_hypothesis": "可能把向东和向南对应的维度写反了。",
    }


def test_tutor_requires_immutable_preview_approval_and_consumes_once(client, app, tokens):
    workspace, _, run_id = prepare_failed_run(client, app, tokens)
    headers = ui_headers(tokens)
    preview_response = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/tutor-previews",
        headers=headers,
        json=preview_payload(run_id),
    )
    assert preview_response.status_code == 200
    preview = preview_response.json()
    serialized = json.dumps(preview, ensure_ascii=False)
    assert "隐藏秘密输入" not in serialized
    assert "solution.py" in serialized
    assert "hidden_tests" in preview["excluded_categories"]
    assert all("content" not in item for item in preview["manifest"]["items"])

    not_approved = client.post(
        "/api/v1/tutor-request-jobs",
        headers=headers,
        json={
            "preview_id": preview["id"],
            "manifest_hash": preview["manifest_hash"],
            "hint_level": "diagnostic_questions",
        },
    )
    assert not_approved.status_code == 409

    approved = client.post(
        f"/api/v1/transfer-previews/{preview['id']}/approve",
        headers=headers,
    )
    assert approved.status_code == 200
    hint = client.post(
        "/api/v1/tutor-request-jobs",
        headers=headers,
        json={
            "preview_id": preview["id"],
            "manifest_hash": preview["manifest_hash"],
            "hint_level": "diagnostic_questions",
        },
    )
    assert hint.status_code == 200
    result = hint.json()
    assert result["validation_status"] == "safe_fallback"
    response = result["response"]
    assert response["response_type"] == "diagnostic_questions"
    assert response["questions"]
    response_text = json.dumps(response, ensure_ascii=False)
    assert "```" not in response_text
    assert "完整代码" not in response_text
    assert "隐藏秘密输入" not in response_text

    replay = client.post(
        "/api/v1/tutor-request-jobs",
        headers=headers,
        json={
            "preview_id": preview["id"],
            "manifest_hash": preview["manifest_hash"],
            "hint_level": "diagnostic_questions",
        },
    )
    assert replay.status_code == 409


def test_tutor_preview_is_invalidated_when_source_changes(client, app, tokens):
    workspace, _, run_id = prepare_failed_run(client, app, tokens)
    headers = ui_headers(tokens)
    preview = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/tutor-previews",
        headers=headers,
        json=preview_payload(run_id),
    ).json()
    assert client.post(
        f"/api/v1/transfer-previews/{preview['id']}/approve",
        headers=headers,
    ).status_code == 200
    workspace_path = app.state.runtime.labs.resolve_workspace_path(workspace["id"])
    (workspace_path / "solution.py").write_text(
        "def plan_path(row, column):\n    return [(row, column)]\n",
        encoding="utf-8",
    )
    request = client.post(
        "/api/v1/tutor-request-jobs",
        headers=headers,
        json={
            "preview_id": preview["id"],
            "manifest_hash": preview["manifest_hash"],
            "hint_level": "knowledge_recall",
        },
    )
    assert request.status_code == 409
    assert "源代码已变化" in request.json()["error"]["message"]
    current = client.get(
        f"/api/v1/transfer-previews/{preview['id']}",
        headers=headers,
    ).json()
    assert current["status"] == "invalidated"


def test_tutor_rejects_missing_independent_analysis(client, app, tokens):
    workspace, _, run_id = prepare_failed_run(client, app, tokens)
    payload = preview_payload(run_id)
    payload["error_hypothesis"] = "x"
    response = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/tutor-previews",
        headers=ui_headers(tokens),
        json=payload,
    )
    assert response.status_code == 422

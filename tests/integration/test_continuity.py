from __future__ import annotations

from sqlalchemy import text


def ui_headers(tokens, *, idempotency_key: str | None = None):
    headers = {"Authorization": f"Bearer {tokens[0]}"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def _start_primary_session(client, tokens):
    enrollment = client.post(
        "/api/v1/enrollment-trials",
        headers=ui_headers(tokens),
        json={
            "package_record_id": "cs-local-starter",
            "role": "primary",
        },
    ).json()
    activated = client.post(
        f"/api/v1/enrollments/{enrollment['id']}/activate",
        headers=ui_headers(tokens),
        json={"expected_version": enrollment["version"]},
    ).json()
    session = client.post(
        "/api/v1/study-sessions",
        headers=ui_headers(tokens),
        json={"task_id": "starter-teach"},
    ).json()["session"]
    return activated, session


def test_recovery_case_diagnoses_without_creating_task_debt(client, app, tokens):
    no_interruption = client.post(
        "/api/v1/recovery-cases",
        headers=ui_headers(tokens),
    )
    assert no_interruption.status_code == 409

    _enrollment, session = _start_primary_session(client, tokens)
    created = client.post(
        "/api/v1/recovery-cases",
        headers=ui_headers(tokens),
    )
    assert created.status_code == 200
    case = created.json()
    assert case["session_id"] == session["id"]
    assert case["status"] == "open"

    cause = client.post(
        f"/api/v1/recovery-cases/{case['id']}/cause",
        headers=ui_headers(tokens),
        json={"cause": "knowledge", "note": "概念连接仍不稳定。"},
    )
    assert cause.status_code == 200
    diagnosed = client.post(
        f"/api/v1/recovery-cases/{case['id']}/diagnostic-jobs",
        headers=ui_headers(tokens),
    ).json()
    assert diagnosed["status"] == "diagnosed"
    assert diagnosed["diagnostic"]["task_debt_created"] is False
    assert diagnosed["diagnostic"]["recommended_actions"] == [
        "review_first",
        "resume_session",
    ]

    before = app.state.runtime.learning.recovery_status()["pending_task_count"]
    applied = client.post(
        f"/api/v1/recovery-cases/{case['id']}/apply",
        headers=ui_headers(tokens),
        json={"action": "resume_session"},
    ).json()
    after = app.state.runtime.learning.recovery_status()["pending_task_count"]
    assert applied["status"] == "applied"
    assert applied["applied_action"] == "resume_session"
    assert before == after
    with app.state.runtime.engine.connect() as connection:
        assert connection.execute(
            text("SELECT status FROM learning_sessions WHERE id = :id"),
            {"id": session["id"]},
        ).scalar_one() == "active"


def test_progress_report_is_private_immutable_and_idempotent(client, tokens):
    first = client.post(
        "/api/v1/report-generation-jobs",
        headers=ui_headers(tokens, idempotency_key="progress-report-once"),
        json={"report_type": "progress"},
    )
    assert first.status_code == 200
    report = first.json()
    assert len(report["snapshot_hash"]) == 64
    assert all(value is False for value in report["content"]["privacy"].values())
    assert "markdown" not in report

    replay = client.post(
        "/api/v1/report-generation-jobs",
        headers=ui_headers(tokens, idempotency_key="progress-report-once"),
        json={"report_type": "progress"},
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == report["id"]

    conflict = client.post(
        "/api/v1/report-generation-jobs",
        headers=ui_headers(tokens, idempotency_key="progress-report-once"),
        json={"report_type": "recovery"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"

    markdown = client.get(
        report["markdown_path"],
        headers=ui_headers(tokens),
    )
    assert markdown.status_code == 200
    assert markdown.headers["content-type"].startswith("text/markdown")
    assert "# CS Academy Local 学习报告" in markdown.text
    assert "不包含作答、笔记、代码、路径或隐藏测试正文" in markdown.text

    mastery = client.get("/api/v1/mastery", headers=ui_headers(tokens))
    assert mastery.status_code == 200
    assert mastery.json()["derived_only"] is True

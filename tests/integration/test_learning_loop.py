from __future__ import annotations


def ui_headers(tokens):
    return {"Authorization": f"Bearer {tokens[0]}"}


def test_profile_course_and_primary_slot_rules(client, tokens):
    headers = ui_headers(tokens)
    profile = client.patch(
        "/api/v1/settings",
        headers=headers,
        json={"timezone": "Asia/Shanghai", "locale": "zh-CN"},
    )
    assert profile.status_code == 200
    assert profile.json()["configured"] is True

    courses = client.get("/api/v1/course-packages", headers=headers).json()["items"]
    assert courses[0]["id"] == "cs-local-starter"

    enrollment = client.post(
        "/api/v1/enrollment-trials",
        headers=headers,
        json={"package_record_id": "cs-local-starter", "role": "primary"},
    )
    assert enrollment.status_code == 200
    enrolled = enrollment.json()

    paused = client.post(
        f"/api/v1/enrollments/{enrolled['id']}/activate",
        headers=headers,
        json={"expected_version": enrolled["version"]},
    )
    assert paused.status_code == 200
    active = paused.json()
    paused = client.post(
        f"/api/v1/enrollments/{active['id']}/pause",
        headers=headers,
        json={"expected_version": active["version"]},
    )
    assert paused.json()["status"] == "paused"

    second_primary = client.post(
        "/api/v1/enrollment-trials",
        headers=headers,
        json={"package_record_id": "cs-local-starter", "role": "primary"},
    )
    assert second_primary.status_code == 409
    assert second_primary.json()["error"]["code"] == "ENROLLMENT_CONFLICT"


def test_today_session_resume_completion_and_review_are_idempotent(client, tokens):
    headers = ui_headers(tokens)
    enrolled = client.post(
        "/api/v1/enrollment-trials",
        headers=headers,
        json={"package_record_id": "cs-local-starter", "role": "primary"},
    ).json()
    enrolled = client.post(
        f"/api/v1/enrollments/{enrolled['id']}/activate",
        headers=headers,
        json={"expected_version": enrolled["version"]},
    ).json()
    today = client.get("/api/v1/today/brief", headers=headers).json()
    assert today["next_task"]["id"] == "starter-teach"

    first = client.post(
        "/api/v1/study-sessions",
        headers=headers,
        json={"task_id": today["next_task"]["id"]},
    ).json()
    second = client.post(
        "/api/v1/study-sessions",
        headers=headers,
        json={"task_id": today["next_task"]["id"]},
    ).json()
    assert first["resumed"] is False
    assert second["resumed"] is True
    assert second["session"]["id"] == first["session"]["id"]

    session_id = first["session"]["id"]
    saved = client.post(
        f"/api/v1/study-sessions/{session_id}/stages/practice/start",
        headers=headers,
        json={"stage": "practice", "resume": {"draft": "先写一个反例"}},
    )
    assert saved.status_code == 200
    assert saved.json()["resume"]["draft"] == "先写一个反例"

    note = client.post(
        "/api/v1/quick-notes",
        headers=headers,
        json={"session_id": session_id, "body": "我需要验证边界条件。"},
    )
    assert note.status_code == 200

    completed = client.post(
        f"/api/v1/study-sessions/{session_id}/complete",
        headers=headers,
        json={"reflection": "先声明假设，再用反例验证。"},
    )
    repeated = client.post(
        f"/api/v1/study-sessions/{session_id}/complete",
        headers=headers,
        json={"reflection": "重复请求不应新增完成证据。"},
    )
    assert completed.status_code == 200
    assert repeated.status_code == 200
    assert repeated.json()["status"] == "completed"

    next_today = client.get("/api/v1/today/brief", headers=headers).json()
    assert next_today["next_task"]["id"] == "starter-practice"
    reviews = client.get("/api/v1/reviews/today", headers=headers).json()["items"]
    assert len(reviews) == 1
    review = client.post(
        f"/api/v1/reviews/{reviews[0]['id']}/complete",
        headers=headers,
        json={"answer": "目标是形成可检查的理解证据。"},
    )
    assert review.status_code == 200
    assert review.json()["status"] == "completed"

    stale_update = client.post(
        f"/api/v1/enrollments/{enrolled['id']}/pause",
        headers=headers,
        json={"expected_version": enrolled["version"] + 1},
    )
    assert stale_update.status_code == 409


def test_recovery_status_prioritizes_interrupted_context_without_task_debt(client, tokens):
    headers = ui_headers(tokens)
    enrolled = client.post(
        "/api/v1/enrollment-trials",
        headers=headers,
        json={"package_record_id": "cs-local-starter", "role": "primary"},
    ).json()
    enrolled = client.post(
        f"/api/v1/enrollments/{enrolled['id']}/activate",
        headers=headers,
        json={"expected_version": enrolled["version"]},
    ).json()
    today = client.get("/api/v1/today/brief", headers=headers).json()
    client.post(
        "/api/v1/study-sessions",
        headers=headers,
        json={"task_id": today["next_task"]["id"]},
    )

    recovery = client.get("/api/v1/recovery/status", headers=headers)

    assert recovery.status_code == 200
    value = recovery.json()
    assert value["required"] is True
    assert value["causes"] == ["interrupted_session"]
    assert value["next_action"] == "resume_interrupted_session"
    assert value["task_debt_created"] is False

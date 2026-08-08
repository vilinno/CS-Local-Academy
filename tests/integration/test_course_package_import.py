from __future__ import annotations

from pathlib import Path

from scripts.course_cli import pack


SAMPLE = Path("courses/cs106a-local-sample")


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def register_archive(client, core_token: str, archive: Path) -> str:
    response = client.post(
        "/bridge/v1/file-handles",
        headers=auth(core_token),
        json={
            "category": "course_package",
            "display_name": archive.name,
            "source_path": str(archive.resolve()),
        },
    )
    assert response.status_code == 200
    return response.json()["file_handle_id"]


def test_locked_cs106a_sample_imports_as_validated_without_execution_authority(
    client,
    tokens,
    tmp_path,
):
    archive = tmp_path / "cs106a-u0-sample.academy-course"
    pack(SAMPLE, archive, learning_gate=True)
    handle_id = register_archive(client, tokens[1], archive)

    imported = client.post(
        "/api/v1/course-packages/import-jobs",
        headers=auth(tokens[0]),
        json={"file_handle_id": handle_id},
    )

    assert imported.status_code == 200
    package_record = imported.json()["package_record"]
    assert package_record["package_key"] == "local.cs106a.u0-sample"
    assert package_record["package_version"] == "0.2.0"
    assert package_record["lifecycle_status"] == "Validated"
    assert package_record["warnings"] == []

    listed = client.get("/api/v1/course-packages", headers=auth(tokens[0])).json()
    assert listed["package_records"] == [package_record]
    stored = (
        client.app.state.settings.data_dir
        / "course-packages"
        / package_record["id"]
        / "package.academy-course"
    )
    assert stored.read_bytes() == archive.read_bytes()


def test_course_package_import_handle_is_single_use(client, tokens, tmp_path):
    archive = tmp_path / "cs106a-u0-sample.academy-course"
    pack(SAMPLE, archive, learning_gate=True)
    handle_id = register_archive(client, tokens[1], archive)
    payload = {"file_handle_id": handle_id}

    first = client.post(
        "/api/v1/course-packages/import-jobs",
        headers=auth(tokens[0]),
        json=payload,
    )
    repeated = client.post(
        "/api/v1/course-packages/import-jobs",
        headers=auth(tokens[0]),
        json=payload,
    )

    assert first.status_code == 200
    assert repeated.status_code == 400
    assert repeated.json()["error"]["code"] == "COURSE_PACKAGE_IMPORT_REJECTED"


def test_course_package_requires_separate_trust_execution_and_pins_enrollment(
    client,
    tokens,
    tmp_path,
):
    archive = tmp_path / "cs106a-u0-sample.academy-course"
    pack(SAMPLE, archive, learning_gate=True)
    handle_id = register_archive(client, tokens[1], archive)
    headers = auth(tokens[0])
    record = client.post(
        "/api/v1/course-packages/import-jobs",
        headers=headers,
        json={"file_handle_id": handle_id},
    ).json()["package_record"]

    premature = client.post(
        f"/api/v1/course-packages/{record['id']}/execution-authorizations",
        headers=headers,
    )
    assert premature.status_code == 409

    incomplete_trust = client.post(
        f"/api/v1/course-packages/{record['id']}/trust-decisions",
        headers=headers,
        json={
            "source_reviewed": True,
            "licenses_reviewed": True,
            "dockerfile_reviewed": False,
            "remote_inputs_reviewed": True,
        },
    )
    assert incomplete_trust.status_code == 409

    trusted = client.post(
        f"/api/v1/course-packages/{record['id']}/trust-decisions",
        headers=headers,
        json={
            "source_reviewed": True,
            "licenses_reviewed": True,
            "dockerfile_reviewed": True,
            "remote_inputs_reviewed": True,
            "reason": "测试中显式核对",
        },
    )
    assert trusted.status_code == 200
    assert trusted.json()["lifecycle_status"] == "Trusted"
    assert trusted.json()["trust_record"]["content_hash"] == record["content_hash"]

    executable = client.post(
        f"/api/v1/course-packages/{record['id']}/execution-authorizations",
        headers=headers,
    )
    assert executable.status_code == 200, executable.text
    assert executable.json()["lifecycle_status"] == "Executable"
    assert executable.json()["execution_audit"]["runtime_network"] == "none"

    courses = client.get("/api/v1/course-packages", headers=headers).json()["items"]
    imported_course = next(item for item in courses if item["id"] == record["id"])
    assert imported_course["source_kind"] == "course_package"

    enrollment = client.post(
        "/api/v1/enrollment-trials",
        headers=headers,
        json={"package_record_id": record["id"], "role": "primary"},
    )
    assert enrollment.status_code == 200, enrollment.text
    enrolled = enrollment.json()
    assert enrolled["package_version"] == record["package_version"]
    assert enrolled["content_hash"] == record["content_hash"]
    assert enrolled["lock_hash"] == record["lock_hash"]
    assert enrolled["grader_version"].startswith("content-sha256:")

    active = client.post(
        f"/api/v1/enrollments/{enrolled['id']}/activate",
        headers=headers,
        json={"expected_version": enrolled["version"]},
    )
    assert active.status_code == 200
    package_after_activation = client.get(
        f"/api/v1/course-packages/{record['id']}",
        headers=headers,
    ).json()
    assert package_after_activation["lifecycle_status"] == "Active"

    today = client.get("/api/v1/today/brief", headers=headers).json()
    assert today["next_task"]["course_id"] == record["id"]
    assert today["next_task"]["kind"] == "lesson"
    assert today["next_task"]["target_definition_id"]

    started = client.post(
        "/api/v1/study-sessions",
        headers=headers,
        json={"task_id": today["next_task"]["id"]},
    )
    assert started.status_code == 200, started.text
    session = started.json()["session"]
    assert session["current_stage"] == "retrieval"
    assert session["delivery"]["current"]["resources"][0]["resource_key"] == (
        "u00-prior-experience-prompt"
    )
    assert "开始前的独立判断" in session["delivery"]["current"]["resources"][0]["content_text"]
    assert "correct_option_id" not in started.text

    too_short = client.post(
        f"/api/v1/study-sessions/{session['id']}/stages/retrieval/complete",
        headers=headers,
        json={"response": {"text": "不知道"}},
    )
    assert too_short.status_code == 409
    instruction = client.post(
        f"/api/v1/study-sessions/{session['id']}/stages/retrieval/complete",
        headers=headers,
        json={
            "response": {
                "text": "环境可学习至少要能运行解释器，并能用可重复测试检查版本和输出。"
            }
        },
    )
    assert instruction.status_code == 200, instruction.text
    assert instruction.json()["current_stage"] == "instruction"
    practice = client.post(
        f"/api/v1/study-sessions/{session['id']}/stages/instruction/complete",
        headers=headers,
        json={
            "response": {
                "text": "看过内容只证明接触；在新输入上独立完成并说明依据才是应用证据。"
            }
        },
    )
    assert practice.status_code == 200, practice.text
    practice_session = practice.json()
    assert practice_session["current_stage"] == "practice"
    assert "correct_option_id" not in practice.text
    assert "correct_option_ids" not in practice.text
    assert "correct_feedback" not in practice.text
    assert "incorrect_feedback" not in practice.text
    items = {
        item["item_key"]: item
        for item in practice_session["delivery"]["current"]["assessment_group"]["items"]
    }

    wrong = client.post(
        f"/api/v1/assessment-items/{items['u00-evidence-classification']['id']}/attempts",
        headers=headers,
        json={"session_id": session["id"], "answer": "opened"},
    )
    assert wrong.status_code == 200
    assert wrong.json()["outcome"] == "incorrect"
    correct = client.post(
        f"/api/v1/assessment-items/{items['u00-evidence-classification']['id']}/attempts",
        headers=headers,
        json={"session_id": session["id"], "answer": "transferred"},
    )
    assert correct.json()["outcome"] == "correct"
    open_answer = client.post(
        f"/api/v1/assessment-items/{items['u00-evidence-example']['id']}/attempts",
        headers=headers,
        json={
            "session_id": session["id"],
            "answer": "只是看完一页是接触；不看旧答案在新输入上完成并解释依据才是应用证据。",
        },
    )
    assert open_answer.json()["outcome"] == "submitted"
    observation = client.post(
        f"/api/v1/assessment-items/{items['u00-run-observation']['id']}/attempts",
        headers=headers,
        json={"session_id": session["id"], "answer": ["major", "minor"]},
    )
    assert observation.json()["outcome"] == "correct"

    reflection = client.post(
        f"/api/v1/study-sessions/{session['id']}/stages/practice/complete",
        headers=headers,
        json={"response": {}},
    )
    assert reflection.status_code == 200, reflection.text
    assert reflection.json()["current_stage"] == "reflection"
    completed = client.post(
        f"/api/v1/study-sessions/{session['id']}/complete",
        headers=headers,
        json={
            "reflection": (
                "我原先把能运行一次当成环境就绪，现在会分别记录解释器版本、"
                "公开测试结果和失败现象，并先区分环境事实与代码事实。"
            )
        },
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"

    next_today = client.get("/api/v1/today/brief", headers=headers).json()
    assert next_today["next_task"]["kind"] == "lab"
    lab_id = next_today["next_task"]["target_definition_id"]
    definitions = client.get("/api/v1/lab-definitions", headers=headers).json()["items"]
    package_lab = next(item for item in definitions if item["id"] == lab_id)
    assert package_lab["learning_task_id"] == next_today["next_task"]["id"]
    assert "definition_json" not in package_lab

    workspace = client.post(
        f"/api/v1/lab-definitions/{lab_id}/workspaces",
        headers=headers,
    )
    assert workspace.status_code == 200, workspace.text
    workspace_value = workspace.json()
    assert workspace_value["editable_files"] == ["diagnose.py"]
    workspace_path = client.app.state.runtime.labs.resolve_workspace_path(workspace_value["id"])
    assert (workspace_path / "diagnose.py").is_file()
    assert not (workspace_path / "tests").exists()
    snapshot = client.post(
        f"/api/v1/lab-workspaces/{workspace_value['id']}/snapshots",
        headers=headers,
    )
    assert snapshot.status_code == 200, snapshot.text
    assert snapshot.json()["file_count"] == 1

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
    pack(SAMPLE, archive)
    handle_id = register_archive(client, tokens[1], archive)

    imported = client.post(
        "/api/v1/course-packages/import-jobs",
        headers=auth(tokens[0]),
        json={"file_handle_id": handle_id},
    )

    assert imported.status_code == 200
    package_record = imported.json()["package_record"]
    assert package_record["package_key"] == "local.cs106a.u0-sample"
    assert package_record["package_version"] == "0.1.0"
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
    pack(SAMPLE, archive)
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
    pack(SAMPLE, archive)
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

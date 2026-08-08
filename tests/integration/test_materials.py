from __future__ import annotations

import json
from pathlib import Path

from pypdf import PdfWriter


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def register_document(client, core_token: str, source: Path) -> str:
    response = client.post(
        "/bridge/v1/file-handles",
        headers=auth(core_token),
        json={
            "category": "user_document",
            "display_name": source.name,
            "source_path": str(source.resolve()),
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["file_handle_id"]


def test_markdown_material_search_notes_and_backup_are_local_and_recoverable(
    client,
    tokens,
    tmp_path,
):
    ui_token, core_token = tokens
    source = tmp_path / "循环不变量.md"
    source.write_text(
        """
# 循环不变量

循环不变量必须在初始化、保持和终止三个时点分别检查。

## 边界条件

空输入和单元素输入可以暴露初始化错误。
""".strip(),
        encoding="utf-8",
    )
    handle_id = register_document(client, core_token, source)
    imported = client.post(
        "/api/v1/user-documents/import-jobs",
        headers=auth(ui_token),
        json={
            "file_handle_id": handle_id,
            "course_id": "cs-local-starter",
            "title": "循环不变量教材摘记",
        },
    )

    assert imported.status_code == 200, imported.text
    document = imported.json()["document"]
    serialized = json.dumps(imported.json(), ensure_ascii=False)
    assert document["status"] == "ready"
    assert document["mime_type"] == "text/markdown"
    assert document["course_id"] == "cs-local-starter"
    assert document["locator_count"] == 2
    assert document["sha256"]
    assert str(tmp_path.resolve()) not in serialized
    assert "relative_path" not in serialized
    assert "file_record_id" not in serialized

    replay = client.post(
        "/api/v1/user-documents/import-jobs",
        headers=auth(ui_token),
        json={"file_handle_id": handle_id},
    )
    assert replay.status_code == 400
    assert replay.json()["error"]["code"] == "DOCUMENT_HANDLE_INVALID"

    searched = client.get(
        "/api/v1/user-documents",
        headers=auth(ui_token),
        params={"query": "初始化错误"},
    )
    assert searched.status_code == 200
    assert [item["id"] for item in searched.json()["items"]] == [document["id"]]

    locators = client.get(
        f"/api/v1/user-documents/{document['id']}/locators",
        headers=auth(ui_token),
    )
    assert locators.status_code == 200
    assert [item["label"] for item in locators.json()["items"]] == [
        "循环不变量",
        "边界条件",
    ]
    assert "循环不变量必须" in locators.json()["items"][0]["content_text"]

    created_note = client.post(
        "/api/v1/learning-notes",
        headers=auth(ui_token),
        json={
            "title": "不变量检查清单",
            "body_markdown": "- 初始化\n- 保持\n- 终止",
            "course_id": "cs-local-starter",
            "unit_key": "u00",
            "objective_key": "loop-invariant",
        },
    )
    assert created_note.status_code == 200, created_note.text
    note = created_note.json()
    assert note["version"] == 1
    assert note["course_title"] == "CS 学习闭环试学"

    updated_note = client.patch(
        f"/api/v1/learning-notes/{note['id']}",
        headers=auth(ui_token),
        json={
            "expected_version": note["version"],
            "title": "不变量检查清单",
            "body_markdown": "- 初始化\n- 保持\n- 终止\n- 写出反例",
            "course_id": "cs-local-starter",
            "unit_key": "u00",
            "objective_key": "loop-invariant",
        },
    )
    assert updated_note.status_code == 200, updated_note.text
    assert updated_note.json()["version"] == 2
    assert "写出反例" in updated_note.json()["body_markdown"]

    stale_update = client.patch(
        f"/api/v1/learning-notes/{note['id']}",
        headers=auth(ui_token),
        json={
            "expected_version": 1,
            "title": "过期写入",
            "body_markdown": "不应覆盖新版本",
        },
    )
    assert stale_update.status_code == 409
    assert stale_update.json()["error"]["code"] == "LEARNING_NOTE_CONFLICT"

    inventory = client.get("/api/v1/privacy/data-inventory", headers=auth(ui_token))
    assert inventory.status_code == 200
    assert inventory.json()["counts"]["user_documents"] == 1
    assert inventory.json()["counts"]["document_locators"] == 2
    assert inventory.json()["counts"]["learning_notes"] == 1

    backup = client.post("/api/v1/backup-jobs", headers=auth(ui_token))
    assert backup.status_code == 200, backup.text
    validation = client.post(
        "/api/v1/restore-validation-jobs",
        headers=auth(ui_token),
        json={"backup_id": backup.json()["id"]},
    )
    assert validation.status_code == 200, validation.text
    assert validation.json()["document_reference_count"] == 1

    backup_dir = (
        client.app.state.settings.data_dir
        / "backups"
        / backup.json()["id"]
    )
    manifest = json.loads(
        (backup_dir / "backup_manifest.json").read_text(encoding="utf-8")
    )
    document_files = [
        item for item in manifest["files"] if item["category"] == "user_document"
    ]
    assert len(document_files) == 1
    backed_up_document = backup_dir / document_files[0]["relative_path"]
    backed_up_document.write_text("tampered", encoding="utf-8")
    tampered = client.post(
        "/api/v1/restore-validation-jobs",
        headers=auth(ui_token),
        json={"backup_id": backup.json()["id"]},
    )
    assert tampered.status_code == 409
    assert tampered.json()["error"]["code"] == "RESTORE_VALIDATION_FAILED"


def test_pdf_page_locator_and_invalid_text_fail_closed(client, tokens, tmp_path):
    ui_token, core_token = tokens
    pdf_path = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    with pdf_path.open("wb") as stream:
        writer.write(stream)
    pdf_handle = register_document(client, core_token, pdf_path)
    imported_pdf = client.post(
        "/api/v1/user-documents/import-jobs",
        headers=auth(ui_token),
        json={"file_handle_id": pdf_handle},
    )

    assert imported_pdf.status_code == 200, imported_pdf.text
    document = imported_pdf.json()["document"]
    assert document["mime_type"] == "application/pdf"
    assert document["page_count"] == 1
    assert document["locator_count"] == 1
    assert document["status"] == "text_unavailable"
    locators = client.get(
        f"/api/v1/user-documents/{document['id']}/locators",
        headers=auth(ui_token),
    ).json()["items"]
    assert locators[0]["label"] == "第 1 页"
    assert locators[0]["content_text"] == ""

    invalid_text = tmp_path / "binary.txt"
    invalid_text.write_bytes(b"\xff\xfe\x00\x01")
    invalid_handle = register_document(client, core_token, invalid_text)
    rejected = client.post(
        "/api/v1/user-documents/import-jobs",
        headers=auth(ui_token),
        json={"file_handle_id": invalid_handle},
    )
    assert rejected.status_code == 400
    assert rejected.json()["error"]["code"] == "DOCUMENT_IMPORT_REJECTED"

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import text

from academy_core.config import Settings
from academy_core.main import create_app


def ui_headers(tokens):
    return {"Authorization": f"Bearer {tokens[0]}"}


def seed_core_evidence(client, app, tokens):
    headers = ui_headers(tokens)
    client.post(
        "/api/v1/quick-notes",
        headers=headers,
        json={"body": "备份必须保留这条不可重建的学习问题。"},
    ).raise_for_status()
    workspace = client.post(
        "/api/v1/lab-definitions/cs106a-u2-grid-path/workspaces",
        headers=headers,
    ).json()
    snapshot = client.post(
        f"/api/v1/lab-workspaces/{workspace['id']}/snapshots",
        headers=headers,
    ).json()
    return workspace, snapshot


def test_core_backup_validates_and_restores_without_orphan_snapshot_evidence(
    client,
    app,
    tokens,
    tmp_path,
):
    _, snapshot = seed_core_evidence(client, app, tokens)
    headers = ui_headers(tokens)
    created = client.post("/api/v1/backup-jobs", headers=headers)
    assert created.status_code == 200
    backup = created.json()
    assert backup["complete"] is True
    assert "path" not in backup
    assert any(item["path"] == "workspaces" for item in backup["exclusions"])

    validation = client.post(
        "/api/v1/restore-validation-jobs",
        headers=headers,
        json={"backup_id": backup["id"]},
    )
    assert validation.status_code == 200
    assert validation.json()["database_integrity"] == "ok"
    assert validation.json()["foreign_key_issues"] == 0
    assert validation.json()["snapshot_reference_count"] == 1

    restored_dir = tmp_path / "restored-data"
    result = app.state.runtime.backups.restore_to_isolated(
        backup["id"],
        restored_dir,
    )
    assert result["status"] == "restored_to_isolated"
    restored_app = create_app(
        Settings.from_env(data_dir=restored_dir, test_mode=True)
    )
    with TestClient(restored_app):
        with restored_app.state.runtime.engine.connect() as connection:
            assert connection.execute(
                text("SELECT COUNT(*) FROM quick_notes")
            ).scalar_one() == 1
            assert connection.execute(
                text(
                    "SELECT COUNT(*) FROM workspace_snapshots WHERE id = :id"
                ),
                {"id": snapshot["id"]},
            ).scalar_one() == 1
            assert connection.execute(
                text("PRAGMA foreign_key_check")
            ).fetchall() == []
        restored_snapshot = (
            restored_dir / "snapshots" / snapshot["id"] / "solution.py"
        )
        assert restored_snapshot.is_file()


def test_restore_validation_rejects_tampered_snapshot(client, app, tokens):
    _, snapshot = seed_core_evidence(client, app, tokens)
    headers = ui_headers(tokens)
    backup = client.post("/api/v1/backup-jobs", headers=headers).json()
    backup_dir = app.state.runtime.backups.backups_dir / backup["id"]
    (backup_dir / "snapshots" / snapshot["id"] / "solution.py").write_text(
        "tampered",
        encoding="utf-8",
    )
    validation = client.post(
        "/api/v1/restore-validation-jobs",
        headers=headers,
        json={"backup_id": backup["id"]},
    )
    assert validation.status_code == 409
    assert validation.json()["error"]["code"] == "RESTORE_VALIDATION_FAILED"


def test_data_inventory_contains_counts_not_content(client, tokens):
    headers = ui_headers(tokens)
    client.post(
        "/api/v1/quick-notes",
        headers=headers,
        json={"body": "这段正文不能出现在 inventory。"},
    ).raise_for_status()
    inventory = client.get(
        "/api/v1/privacy/data-inventory",
        headers=headers,
    )
    assert inventory.status_code == 200
    payload = inventory.json()
    assert payload["storage"] == "local_only"
    assert payload["counts"]["quick_notes"] == 1
    assert "这段正文" not in str(payload)

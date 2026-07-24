from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from academy_core.config import Settings
from academy_core.main import create_app

def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_health_is_anonymous_and_business_api_requires_ui_token(client, tokens):
    ui_token, core_token = tokens
    assert client.get("/healthz").status_code == 200
    assert client.get("/api/v1/system/status").status_code == 401
    assert client.get("/api/v1/system/status", headers=auth(ui_token)).status_code == 200
    assert client.get("/bridge/v1/file-handles", headers=auth(ui_token)).status_code == 403
    assert client.post(
        "/bridge/v1/file-handles",
        headers=auth(core_token),
        json={"category": "course_package", "display_name": "fixture.zip"},
    ).status_code == 200


def test_runtime_tokens_are_not_persisted(client, tokens):
    ui_token, core_token = tokens
    assert client.get("/api/v1/system/status", headers=auth(ui_token)).status_code == 200
    data_dir = client.app.state.settings.data_dir
    persisted = b"\n".join(path.read_bytes() for path in data_dir.rglob("*") if path.is_file())
    assert ui_token.encode("utf-8") not in persisted
    assert core_token.encode("utf-8") not in persisted


def test_authenticated_api_allows_cors_preflight_without_a_token(client):
    response = client.options(
        "/api/v1/system/status",
        headers={
            "Origin": "http://localhost:1420",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:1420"

    tauri_response = client.options(
        "/api/v1/system/status",
        headers={
            "Origin": "http://tauri.localhost",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert tauri_response.status_code == 200
    assert tauri_response.headers["access-control-allow-origin"] == "http://tauri.localhost"


def test_openapi_exposes_separate_ui_and_core_security_schemes(client):
    document = client.app.openapi()
    schemes = document["components"]["securitySchemes"]
    assert set(schemes) == {"UiBearer", "CoreBearer"}
    assert document["paths"]["/api/v1/system/status"]["get"]["security"] == [{"UiBearer": []}]
    assert document["paths"]["/bridge/v1/file-handles"]["post"]["security"] == [{"CoreBearer": []}]


def test_editor_intent_is_limited_to_the_fixed_registered_workspace(client, tokens):
    _, core_token = tokens
    headers = auth(core_token)
    registered = client.get("/bridge/v1/workspaces/m0-fixed/editor-intent", headers=headers)
    assert registered.status_code == 200
    payload = registered.json()
    assert payload["workspace_id"] == "m0-fixed"
    assert payload["program"] == "code"
    assert payload["intent"] == "open_registered_workspace"
    assert payload["workspace_path"].endswith(r"workspaces\m0-fixed")
    assert client.get("/bridge/v1/workspaces/unknown/editor-intent", headers=headers).status_code == 404


def test_job_progress_cancel_and_sse(client, tokens):
    ui_token, _ = tokens
    headers = auth(ui_token)
    created = client.post("/api/v1/jobs", headers={**headers, "Idempotency-Key": "m0-job-1"}, json={"steps": 3})
    assert created.status_code == 200
    job_id = created.json()["job_id"]
    duplicate = client.post("/api/v1/jobs", headers={**headers, "Idempotency-Key": "m0-job-1"}, json={"steps": 3})
    assert duplicate.json()["job_id"] == job_id
    with client.stream("GET", f"/api/v1/jobs/{job_id}/events", headers={**headers, "Last-Event-ID": "0"}) as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())
    assert "event: queued" in body
    assert "event: completed" in body
    final = client.get(f"/api/v1/jobs/{job_id}", headers=headers).json()
    assert final["status"] == "completed"


def test_job_cancel_reaches_terminal_state(client, tokens):
    ui_token, _ = tokens
    headers = auth(ui_token)
    created = client.post("/api/v1/jobs", headers=headers, json={"steps": 20})
    job_id = created.json()["job_id"]
    cancelled = client.post(f"/api/v1/jobs/{job_id}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelling"

    with client.stream("GET", f"/api/v1/jobs/{job_id}/events", headers=headers) as response:
        body = "".join(response.iter_text())
    assert "event: cancelling" in body
    assert "event: cancelled" in body
    final = client.get(f"/api/v1/jobs/{job_id}", headers=headers).json()
    assert final["status"] == "cancelled"


def test_sse_reconnect_only_returns_events_after_last_event_id(client, tokens):
    ui_token, _ = tokens
    headers = auth(ui_token)
    created = client.post("/api/v1/jobs", headers=headers, json={"steps": 4})
    job_id = created.json()["job_id"]

    with client.stream("GET", f"/api/v1/jobs/{job_id}/events", headers=headers) as response:
        first_body = "".join(response.iter_text())
    first_ids = [int(line.removeprefix("id: ")) for line in first_body.splitlines() if line.startswith("id: ")]
    assert first_ids == sorted(set(first_ids))
    assert len(first_ids) >= 4

    cursor = first_ids[1]
    with client.stream(
        "GET",
        f"/api/v1/jobs/{job_id}/events",
        headers={**headers, "Last-Event-ID": str(cursor)},
    ) as response:
        resumed_body = "".join(response.iter_text())
    resumed_ids = [int(line.removeprefix("id: ")) for line in resumed_body.splitlines() if line.startswith("id: ")]
    assert resumed_ids == [event_id for event_id in first_ids if event_id > cursor]


def test_job_idempotency_key_rejects_different_request_payload(client, tokens):
    ui_token, _ = tokens
    headers = {**auth(ui_token), "Idempotency-Key": "m0-job-conflict"}
    created = client.post("/api/v1/jobs", headers=headers, json={"steps": 2})
    assert created.status_code == 200

    duplicate = client.post("/api/v1/jobs", headers=headers, json={"steps": 2})
    assert duplicate.status_code == 200
    assert duplicate.json()["job_id"] == created.json()["job_id"]

    conflict = client.post("/api/v1/jobs", headers=headers, json={"steps": 3})
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_credential_lease_is_targeted_and_single_use(client, tokens):
    ui_token, core_token = tokens
    created = client.post("/api/v1/jobs", headers=auth(ui_token), json={"steps": 10})
    job_id = created.json()["job_id"]
    response = client.post(
        "/bridge/v1/credential-leases",
        headers=auth(core_token),
        json={"provider_id": "test-provider", "job_id": job_id, "secret": "do-not-log"},
    )
    assert response.status_code == 200
    lease_id = response.json()["lease_id"]
    consumed = client.post(f"/bridge/v1/credential-leases/{lease_id}/consume", headers=auth(core_token))
    assert consumed.status_code == 200
    assert "secret" not in consumed.text
    assert client.post(f"/bridge/v1/credential-leases/{lease_id}/consume", headers=auth(core_token)).status_code == 409


def test_credential_lease_expires_when_target_job_finishes(client, tokens):
    ui_token, core_token = tokens
    created = client.post("/api/v1/jobs", headers=auth(ui_token), json={"steps": 20})
    job_id = created.json()["job_id"]
    lease = client.post(
        "/bridge/v1/credential-leases",
        headers=auth(core_token),
        json={"provider_id": "test-provider", "job_id": job_id, "secret": "do-not-log"},
    ).json()

    with client.stream("GET", f"/api/v1/jobs/{job_id}/events", headers=auth(ui_token)) as response:
        assert "event: completed" in "".join(response.iter_text())

    consumed = client.post(
        f"/bridge/v1/credential-leases/{lease['lease_id']}/consume",
        headers=auth(core_token),
    )
    assert consumed.status_code == 409
    assert "do-not-log" not in consumed.text
    rejected = client.post(
        "/bridge/v1/credential-leases",
        headers=auth(core_token),
        json={"provider_id": "test-provider", "job_id": job_id, "secret": "do-not-log"},
    )
    assert rejected.status_code == 409
    assert "do-not-log" not in rejected.text


def test_expired_credential_lease_secret_is_actively_cleared(client, tokens):
    ui_token, core_token = tokens
    created = client.post("/api/v1/jobs", headers=auth(ui_token), json={"steps": 20})
    job_id = created.json()["job_id"]
    lease = client.post(
        "/bridge/v1/credential-leases",
        headers=auth(core_token),
        json={
            "provider_id": "test-provider",
            "job_id": job_id,
            "secret": "clear-without-consume",
            "expires_in_seconds": 300,
        },
    ).json()
    lease_state = client.app.state.runtime.leases[lease["lease_id"]]
    lease_state["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)

    deadline = time.monotonic() + 2
    while lease_state["secret"] is not None and time.monotonic() < deadline:
        time.sleep(0.02)
    assert lease_state["secret"] is None
    assert lease_state["consumed"] is True


def test_file_handle_is_opaque_single_use_and_expiring(client, tokens):
    _, core_token = tokens
    headers = auth(core_token)
    created = client.post(
        "/bridge/v1/file-handles",
        headers=headers,
        json={"category": "course_package", "display_name": "fixture.zip"},
    )
    handle = created.json()
    assert "path" not in created.text.lower()

    consumed = client.post(f"/bridge/v1/file-handles/{handle['file_handle_id']}/consume", headers=headers)
    assert consumed.status_code == 200
    assert "path" not in consumed.text.lower()
    assert client.post(
        f"/bridge/v1/file-handles/{handle['file_handle_id']}/consume",
        headers=headers,
    ).status_code == 409

    expiring = client.post(
        "/bridge/v1/file-handles",
        headers=headers,
        json={"category": "user_document", "display_name": "notes.pdf"},
    ).json()
    client.app.state.runtime.file_handles[expiring["file_handle_id"]]["expires_at"] = (
        datetime.now(timezone.utc) - timedelta(seconds=1)
    )
    assert client.post(
        f"/bridge/v1/file-handles/{expiring['file_handle_id']}/consume",
        headers=headers,
    ).status_code == 409


def test_file_handle_validates_selected_source_without_returning_absolute_path(client, tokens):
    _, core_token = tokens
    headers = auth(core_token)
    source = client.app.state.settings.data_dir / "selected-notes.md"
    source.write_text("local fixture", encoding="utf-8")

    created = client.post(
        "/bridge/v1/file-handles",
        headers=headers,
        json={
            "category": "user_document",
            "display_name": "selected-notes.md",
            "source_path": str(source),
        },
    )
    assert created.status_code == 200
    assert str(source) not in created.text
    handle_id = created.json()["file_handle_id"]

    consumed = client.post(f"/bridge/v1/file-handles/{handle_id}/consume", headers=headers)
    assert consumed.status_code == 200
    assert str(source) not in consumed.text

    invalid = client.post(
        "/bridge/v1/file-handles",
        headers=headers,
        json={
            "category": "user_document",
            "display_name": "missing.md",
            "source_path": str(source.with_name("missing.md")),
        },
    )
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "FILE_HANDLE_INVALID"


def test_file_handle_enforces_category_type_and_detects_source_changes(client, tokens):
    _, core_token = tokens
    headers = auth(core_token)
    executable = client.app.state.settings.data_dir / "unexpected.exe"
    executable.write_bytes(b"MZ")
    rejected = client.post(
        "/bridge/v1/file-handles",
        headers=headers,
        json={
            "category": "user_document",
            "display_name": executable.name,
            "source_path": str(executable),
        },
    )
    assert rejected.status_code == 400
    assert rejected.json()["error"]["code"] == "FILE_HANDLE_INVALID"

    document = client.app.state.settings.data_dir / "notes.md"
    document.write_text("before", encoding="utf-8")
    created = client.post(
        "/bridge/v1/file-handles",
        headers=headers,
        json={
            "category": "user_document",
            "display_name": document.name,
            "source_path": str(document),
        },
    )
    document.write_text("after source changed", encoding="utf-8")
    consumed = client.post(
        f"/bridge/v1/file-handles/{created.json()['file_handle_id']}/consume",
        headers=headers,
    )
    assert consumed.status_code == 409


def test_transfer_preview_approval_and_consume_are_hash_bound(client, tokens):
    ui_token, _ = tokens
    headers = auth(ui_token)
    preview_response = client.post(
        "/api/v1/transfer-previews",
        headers=headers,
        json={
            "purpose": "tutor_hint",
            "provider": "test-provider",
            "model": "test-model",
            "items": [{"name": "main.py", "category": "L1_confirmed_send", "content": "print(1)"}],
        },
    )
    assert preview_response.status_code == 200
    preview = preview_response.json()
    assert "staging_path" not in preview["manifest"]["items"][0]
    assert client.post(f"/api/v1/transfer-previews/{preview['id']}/approve", headers=headers).status_code == 200
    consumed = client.post(
        f"/api/v1/transfer-previews/{preview['id']}/consume",
        headers=headers,
        json={"provider": "test-provider", "model": "test-model", "manifest_hash": preview["manifest_hash"]},
    )
    assert consumed.status_code == 200
    assert client.post(
        f"/api/v1/transfer-previews/{preview['id']}/consume",
        headers=headers,
        json={"provider": "test-provider", "model": "test-model", "manifest_hash": preview["manifest_hash"]},
    ).status_code == 409


def test_transfer_preview_survives_restart_and_cleans_private_staging(tmp_path):
    settings = Settings.from_env(data_dir=tmp_path / "transfer-restart", test_mode=True)
    headers = auth(settings.ui_token)
    first_app = create_app(settings)
    with TestClient(first_app) as first:
        preview = first.post(
            "/api/v1/transfer-previews",
            headers=headers,
            json={
                "purpose": "tutor_hint",
                "provider": "test-provider",
                "model": "test-model",
                "items": [
                    {
                        "name": "main.py",
                        "category": "L1_confirmed_send",
                        "content": "print('restart-safe')",
                    }
                ],
            },
        ).json()
        assert first.post(
            f"/api/v1/transfer-previews/{preview['id']}/approve",
            headers=headers,
        ).status_code == 200

    second_app = create_app(settings)
    with TestClient(second_app) as second:
        consumed = second.post(
            f"/api/v1/transfer-previews/{preview['id']}/consume",
            headers=headers,
            json={
                "provider": "test-provider",
                "model": "test-model",
                "manifest_hash": preview["manifest_hash"],
            },
        )
        assert consumed.status_code == 200
        assert second.get(
            f"/api/v1/transfer-previews/{preview['id']}",
            headers=headers,
        ).json()["status"] == "consumed"

    staging_dir = settings.data_dir / "transfer-staging"
    assert not list(staging_dir.glob("*.bin"))
    assert not list(staging_dir.glob("*.preview.json"))


def test_core_shutdown_intent_is_core_authenticated(client, tokens):
    ui_token, core_token = tokens
    assert client.post(
        "/bridge/v1/system/shutdown",
        headers=auth(ui_token),
    ).status_code == 403
    accepted = client.post(
        "/bridge/v1/system/shutdown",
        headers=auth(core_token),
    )
    assert accepted.status_code == 200
    assert accepted.json() == {"status": "stopping"}

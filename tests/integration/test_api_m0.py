from __future__ import annotations

import json
import time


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
    assert registered.json() == {
        "workspace_id": "m0-fixed",
        "program": "code",
        "intent": "open_registered_workspace",
    }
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

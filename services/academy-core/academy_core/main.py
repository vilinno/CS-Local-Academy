from __future__ import annotations

import asyncio
import json
import secrets
import socket
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, AsyncIterator

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from .auth import bearer_token, request_origin_allowed, token_matches
from .config import Settings
from .database import DatabaseInfo, initialize_database
from .errors import error_response
from .jobs import DemoJobService, event_frame
from .storage.runtime import IdempotencyKeyReusedError, RuntimeStore, utc_now
from .transfers import TransferPreviewManager


class JobRequest(BaseModel):
    job_type: str = Field(default="m0_probe", min_length=1, max_length=64)
    steps: int = Field(default=5, ge=1, le=20)


class CredentialLeaseRequest(BaseModel):
    provider_id: str = Field(min_length=1, max_length=128)
    job_id: str = Field(min_length=1, max_length=64)
    secret: str = Field(min_length=1)
    expires_in_seconds: int = Field(default=300, ge=1, le=300)


class FileHandleRequest(BaseModel):
    category: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=255)
    source_path: str | None = Field(default=None, min_length=1)
    expires_in_seconds: int = Field(default=300, ge=1, le=3600)


class TransferPreviewRequest(BaseModel):
    purpose: str = Field(min_length=1, max_length=128)
    provider: str = Field(min_length=1, max_length=128)
    model: str = Field(min_length=1, max_length=128)
    items: list[dict[str, Any]] = Field(default_factory=list)


class TransferConsumeRequest(BaseModel):
    provider: str = Field(min_length=1, max_length=128)
    model: str = Field(min_length=1, max_length=128)
    manifest_hash: str = Field(min_length=64, max_length=64)


class Runtime:
    def __init__(self, settings: Settings):
        self.settings = settings
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        self.engine, self.db_info = initialize_database(settings.data_dir / "academy.db")
        self.store = RuntimeStore(settings.data_dir / "m0-runtime.json")
        self.interrupted_jobs = self.store.reconcile_jobs()
        self.jobs = DemoJobService(self.store)
        self.transfer_manager = TransferPreviewManager(settings.data_dir / "transfer-staging")
        self.leases: dict[str, dict[str, Any]] = {}
        self.file_handles: dict[str, dict[str, Any]] = {}
        fixed_workspace_id = "m0-fixed"
        fixed_workspace_path = settings.data_dir / "workspaces" / fixed_workspace_id
        fixed_workspace_path.mkdir(parents=True, exist_ok=True)
        self.workspace_registry: dict[str, dict[str, str]] = {
            fixed_workspace_id: {"path": str(fixed_workspace_path)}
        }
        self.ready = True


def _free_port(host: str) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def _safe_token_for_test(settings: Settings) -> dict[str, str]:
    return {"ui_token": settings.ui_token, "core_token": settings.core_token}


def create_app(settings: Settings | None = None) -> FastAPI:
    configured = settings or Settings.from_env()
    runtime: Runtime | None = None
    initialization_error: str | None = None
    try:
        runtime = Runtime(configured)
    except Exception as exc:  # ready remains false; details never leave diagnostics.
        initialization_error = type(exc).__name__

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if runtime and configured.emit_ready:
            print(
                json.dumps(
                    {
                        "event": "ready",
                        "port": configured.port,
                        "pid": __import__("os").getpid(),
                        "api_version": configured.api_version,
                        "app_version": configured.app_version,
                    },
                    separators=(",", ":"),
                ),
                flush=True,
            )
        yield

    app = FastAPI(title="CS Academy Local Core", version=configured.api_version, docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.runtime = runtime
    app.state.settings = configured
    app.state.initialization_error = initialization_error
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(configured.allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "Last-Event-ID"],
    )

    def custom_openapi():
        if app.openapi_schema:
            return app.openapi_schema
        document = get_openapi(
            title=app.title,
            version=app.version,
            routes=app.routes,
            description="M0 contract; high-privilege actions remain Tauri Command only.",
        )
        document.setdefault("components", {}).setdefault("securitySchemes", {})
        document["components"]["securitySchemes"].update(
            {
                "UiBearer": {"type": "http", "scheme": "bearer", "description": "内存中的 UI Token"},
                "CoreBearer": {"type": "http", "scheme": "bearer", "description": "仅限 Tauri Core 的内存凭据"},
            }
        )
        for path, operations in document.get("paths", {}).items():
            if path.startswith("/api/v1"):
                for operation in operations.values():
                    if isinstance(operation, dict):
                        operation["security"] = [{"UiBearer": []}]
            elif path.startswith("/bridge/v1"):
                for operation in operations.values():
                    if isinstance(operation, dict):
                        operation["security"] = [{"CoreBearer": []}]
        app.openapi_schema = document
        return document

    app.openapi = custom_openapi  # type: ignore[method-assign]

    @app.middleware("http")
    async def security_boundary(request: Request, call_next):
        path = request.url.path
        if not request_origin_allowed(request, configured.allowed_origins, test_mode=configured.test_mode):
            return error_response(request, "ORIGIN_REJECTED", "请求来源不被允许。", status_code=403)
        if request.method == "OPTIONS":
            return await call_next(request)
        if path != "/healthz" and not configured.test_mode:
            host = request.headers.get("host", "")
            if not (host.startswith("127.0.0.1:") or host.startswith("localhost:")):
                return error_response(request, "HOST_REJECTED", "请求主机不被允许。", status_code=400)
        if path.startswith("/api/v1") and not token_matches(bearer_token(request), configured.ui_token):
            return error_response(request, "AUTH_INVALID", "UI 身份验证失败。", status_code=401)
        if path.startswith("/bridge/v1") and not token_matches(bearer_token(request), configured.core_token):
            return error_response(request, "CORE_CHANNEL_REQUIRED", "需要 Core 通道身份。", status_code=403)
        return await call_next(request)

    def require_runtime(request: Request) -> Runtime:
        value = request.app.state.runtime
        if value is None:
            raise RuntimeError("runtime initialization failed")
        return value

    @app.get("/healthz")
    async def healthz(request: Request):
        if initialization_error:
            return JSONResponse({"status": "unhealthy", "api_version": configured.api_version})
        return {"status": "ready", "api_version": configured.api_version}

    @app.get("/api/v1/system/status")
    async def system_status(request: Request):
        runtime_value = require_runtime(request)
        return {
            "status": "ready" if runtime_value.ready else "starting",
            "api_version": configured.api_version,
            "app_version": configured.app_version,
            "sqlite": {
                "version": runtime_value.db_info.sqlite_version,
                "journal_mode": runtime_value.db_info.journal_mode,
                "wal_supported": runtime_value.db_info.wal_supported,
            },
            "docker": {"status": "dependency_check_deferred"},
            "interrupted_jobs": runtime_value.interrupted_jobs,
        }

    @app.get("/api/v1/runtime/test-tokens")
    async def test_tokens(request: Request):
        if not configured.test_mode:
            return error_response(request, "NOT_FOUND", "资源不存在。", status_code=404)
        return _safe_token_for_test(configured)

    @app.post("/api/v1/jobs")
    async def create_job(request: Request, payload: JobRequest):
        runtime_value = require_runtime(request)
        key = request.headers.get("idempotency-key")
        try:
            job = runtime_value.jobs.create(payload.model_dump(), idempotency_key=key)
        except IdempotencyKeyReusedError:
            return error_response(
                request,
                "IDEMPOTENCY_KEY_REUSED",
                "幂等键已用于不同的请求内容。",
                status_code=409,
            )
        return {"job_id": job["id"], "status": job["status"], "events_path": f"/api/v1/jobs/{job['id']}/events"}

    @app.get("/api/v1/jobs/{job_id}")
    async def get_job(request: Request, job_id: str):
        runtime_value = require_runtime(request)
        job = runtime_value.jobs.get(job_id)
        if not job:
            return error_response(request, "JOB_NOT_FOUND", "任务不存在。", status_code=404)
        return job

    @app.post("/api/v1/jobs/{job_id}/cancel")
    async def cancel_job(request: Request, job_id: str):
        runtime_value = require_runtime(request)
        try:
            return runtime_value.jobs.cancel(job_id)
        except KeyError:
            return error_response(request, "JOB_NOT_FOUND", "任务不存在。", status_code=404)

    @app.post("/api/v1/jobs/{job_id}/retry")
    async def retry_job(request: Request, job_id: str):
        runtime_value = require_runtime(request)
        try:
            return runtime_value.jobs.retry(job_id)
        except (KeyError, ValueError):
            return error_response(request, "JOB_NOT_RETRYABLE", "任务当前不可重试。", status_code=409)

    @app.get("/api/v1/jobs/{job_id}/events")
    async def job_events(request: Request, job_id: str):
        runtime_value = require_runtime(request)
        if not runtime_value.jobs.get(job_id):
            return error_response(request, "JOB_NOT_FOUND", "任务不存在。", status_code=404)
        try:
            last_event_id = int(request.headers.get("last-event-id", "0"))
        except ValueError:
            last_event_id = 0

        async def stream():
            cursor = last_event_id
            idle_rounds = 0
            while idle_rounds < 200:
                events = runtime_value.store.events_after(job_id, cursor)
                if events:
                    idle_rounds = 0
                    for event in events:
                        cursor = event["id"]
                        yield event_frame(event)
                else:
                    idle_rounds += 1
                    job = runtime_value.jobs.get(job_id)
                    if job and job["status"] in {"completed", "failed", "cancelled", "cancelled_with_force", "interrupted"}:
                        break
                    await asyncio.sleep(0.01)

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    @app.post("/bridge/v1/credential-leases")
    async def create_credential_lease(request: Request, payload: CredentialLeaseRequest):
        runtime_value = require_runtime(request)
        job = runtime_value.jobs.get(payload.job_id)
        if not job:
            return error_response(request, "JOB_NOT_FOUND", "任务不存在。", status_code=404)
        if job["status"] in {"completed", "failed", "cancelled", "cancelled_with_force", "interrupted"}:
            return error_response(request, "JOB_NOT_ACTIVE", "任务已结束，不能创建凭据租约。", status_code=409)
        lease_id = secrets.token_hex(16)
        runtime_value.leases[lease_id] = {
            "job_id": payload.job_id,
            "provider_id": payload.provider_id,
            "secret": payload.secret,
            "expires_at": datetime.now(timezone.utc) + timedelta(seconds=payload.expires_in_seconds),
            "consumed": False,
        }
        return {"lease_id": lease_id, "job_id": payload.job_id, "expires_in_seconds": payload.expires_in_seconds}

    @app.post("/bridge/v1/credential-leases/{lease_id}/consume")
    async def consume_credential_lease(request: Request, lease_id: str):
        runtime_value = require_runtime(request)
        lease = runtime_value.leases.get(lease_id)
        if not lease:
            return error_response(request, "CREDENTIAL_LEASE_INVALID", "凭据租约无效或已消费。", status_code=409)
        if lease["consumed"] or lease["expires_at"] <= datetime.now(timezone.utc):
            lease["consumed"] = True
            lease["secret"] = None
            return error_response(request, "CREDENTIAL_LEASE_INVALID", "凭据租约无效或已消费。", status_code=409)
        job = runtime_value.jobs.get(lease["job_id"])
        if not job or job["status"] in {"completed", "failed", "cancelled", "cancelled_with_force", "interrupted"}:
            lease["consumed"] = True
            lease["secret"] = None
            return error_response(request, "CREDENTIAL_LEASE_INVALID", "任务已结束，凭据租约已失效。", status_code=409)
        lease["consumed"] = True
        secret = lease["secret"]
        lease["secret"] = None
        _ = len(secret)
        return {"lease_id": lease_id, "job_id": lease["job_id"], "credential_received": True}

    @app.post("/bridge/v1/file-handles")
    async def create_file_handle(request: Request, payload: FileHandleRequest):
        runtime_value = require_runtime(request)
        source_path = payload.source_path
        if source_path:
            selected_path = Path(source_path)
            if not selected_path.is_absolute() or not selected_path.is_file():
                return error_response(request, "FILE_HANDLE_INVALID", "选择的文件不可用。", status_code=400)
        handle_id = secrets.token_hex(16)
        runtime_value.file_handles[handle_id] = {
            "category": payload.category,
            "display_name": payload.display_name,
            "source_path": source_path,
            "expires_at": datetime.now(timezone.utc) + timedelta(seconds=payload.expires_in_seconds),
            "consumed": False,
        }
        return {"file_handle_id": handle_id, "expires_in_seconds": payload.expires_in_seconds}

    @app.post("/bridge/v1/file-handles/{handle_id}/consume")
    async def consume_file_handle(request: Request, handle_id: str):
        runtime_value = require_runtime(request)
        handle = runtime_value.file_handles.get(handle_id)
        if not handle or handle["consumed"] or handle["expires_at"] <= datetime.now(timezone.utc):
            return error_response(request, "FILE_HANDLE_INVALID", "文件句柄无效、已过期或已消费。", status_code=409)
        handle["consumed"] = True
        return {
            "file_handle_id": handle_id,
            "category": handle["category"],
            "display_name": handle["display_name"],
            "consumed": True,
        }

    @app.get("/bridge/v1/workspaces/{workspace_id}/editor-intent")
    async def editor_intent(request: Request, workspace_id: str):
        runtime_value = require_runtime(request)
        if workspace_id not in runtime_value.workspace_registry:
            return error_response(request, "WORKSPACE_NOT_REGISTERED", "工作区未登记。", status_code=404)
        return {"workspace_id": workspace_id, "program": "code", "intent": "open_registered_workspace"}

    @app.post("/api/v1/transfer-previews")
    async def create_transfer_preview(request: Request, payload: TransferPreviewRequest):
        runtime_value = require_runtime(request)
        if not configured.test_mode:
            return error_response(request, "FILE_HANDLE_REQUIRED", "正式发送预览必须引用受控文件句柄。", status_code=400)
        source_items = []
        for item in payload.items:
            name = str(item.get("name", "selection"))
            category = str(item.get("category", "L1_confirmed_send"))
            content = str(item.get("content", "")).encode("utf-8")
            source_items.append((name, category, content))
        preview = runtime_value.transfer_manager.create(
            purpose=payload.purpose,
            provider=payload.provider,
            model=payload.model,
            items=source_items,
        )
        return runtime_value.store.create_transfer_preview(preview)

    @app.get("/api/v1/transfer-previews/{preview_id}")
    async def get_transfer_preview(request: Request, preview_id: str):
        runtime_value = require_runtime(request)
        preview = runtime_value.store.get_transfer_preview(preview_id)
        if not preview:
            return error_response(request, "TRANSFER_PREVIEW_NOT_FOUND", "发送预览不存在。", status_code=404)
        return preview

    @app.post("/api/v1/transfer-previews/{preview_id}/approve")
    async def approve_transfer_preview(request: Request, preview_id: str):
        runtime_value = require_runtime(request)
        if not configured.test_mode or not runtime_value.store.get_transfer_preview(preview_id):
            return error_response(request, "TRANSFER_PREVIEW_NOT_FOUND", "发送预览不存在。", status_code=404)
        try:
            preview = runtime_value.transfer_manager.approve(preview_id)
        except (KeyError, ValueError):
            return error_response(request, "TRANSFER_PREVIEW_INVALIDATED", "发送预览无法批准。", status_code=409)
        return runtime_value.store.update_transfer_preview(preview_id, **preview)

    @app.post("/api/v1/transfer-previews/{preview_id}/consume")
    async def consume_transfer_preview(request: Request, preview_id: str, payload: TransferConsumeRequest):
        runtime_value = require_runtime(request)
        if not configured.test_mode or not runtime_value.store.get_transfer_preview(preview_id):
            return error_response(request, "TRANSFER_PREVIEW_NOT_FOUND", "发送预览不存在。", status_code=404)
        try:
            contents = runtime_value.transfer_manager.consume(
                preview_id,
                provider=payload.provider,
                model=payload.model,
                current_manifest_hash=payload.manifest_hash,
            )
        except (KeyError, ValueError):
            return error_response(request, "TRANSFER_PREVIEW_CONSUMED", "发送预览已失效或已消费。", status_code=409)
        runtime_value.store.update_transfer_preview(preview_id, status="consumed", consumed_at=utc_now())
        return {"preview_id": preview_id, "status": "consumed", "item_count": len(contents)}

    return app


app = create_app()


def run() -> None:
    settings = Settings.from_env()
    if settings.port == 0:
        settings = Settings(**{**settings.__dict__, "port": _free_port(settings.host)})
    application = create_app(settings)
    uvicorn.run(application, host=settings.host, port=settings.port, log_level="warning", access_log=False)


if __name__ == "__main__":
    run()

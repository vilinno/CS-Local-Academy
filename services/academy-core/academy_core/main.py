from __future__ import annotations

import asyncio
import json
import secrets
import socket
import sqlite3
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, AsyncIterator
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from .auth import bearer_token, request_origin_allowed, token_matches
from .backups import BackupRejected, BackupService
from .config import Settings
from .continuity import (
    ContinuityConflict,
    ContinuityNotFound,
    LearningContinuityService,
)
from .course_packages import CoursePackageImportService
from .database import DatabaseInfo, initialize_database
from .errors import error_response
from .jobs import TERMINAL_STATUSES, DemoJobService, event_frame
from .labs import (
    LabConflict,
    LabNotFound,
    LabService,
    RunnerUnavailable,
)
from .learning import LearningConflict, LearningNotFound, LearningService
from .materials import (
    MaterialsConflict,
    MaterialsNotFound,
    MaterialsRejected,
    MaterialsService,
)
from .storage.runtime import IdempotencyKeyReusedError, RuntimeStore, utc_now
from .transfers import TransferPreviewManager
from .tutor import TutorRejected, TutorService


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


class ProfileUpdateRequest(BaseModel):
    timezone: str = Field(min_length=1, max_length=64)
    locale: str = Field(default="zh-CN", min_length=2, max_length=32)


class EnrollmentCreateRequest(BaseModel):
    package_record_id: str = Field(min_length=1, max_length=64)
    role: str = Field(pattern="^(primary|exploration)$")
    idempotency_key_context: str | None = Field(default=None, max_length=128)


class CoursePackageImportRequest(BaseModel):
    file_handle_id: str = Field(min_length=32, max_length=32)


class CoursePackageTrustDecisionRequest(BaseModel):
    source_reviewed: bool
    licenses_reviewed: bool
    dockerfile_reviewed: bool
    remote_inputs_reviewed: bool
    reason: str | None = Field(default=None, max_length=1000)


class CoursePackageTrustRevocationRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


class EnrollmentUpdateRequest(BaseModel):
    expected_version: int = Field(ge=1)


class SessionStartRequest(BaseModel):
    task_id: str = Field(min_length=1, max_length=64)


class SessionSaveRequest(BaseModel):
    stage: str = Field(
        pattern="^(resume|retrieval|instruction|teaching|practice|lab|assessment|reflection|review)$"
    )
    resume: dict[str, Any] = Field(default_factory=dict)


class SessionStageCompleteRequest(BaseModel):
    response: dict[str, Any] = Field(default_factory=dict)


class SessionCompleteRequest(BaseModel):
    reflection: str = Field(min_length=3, max_length=4000)


class AssessmentAttemptRequest(BaseModel):
    session_id: str = Field(min_length=36, max_length=36)
    answer: str | list[str] | bool


class QuickNoteRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=36)


class UserDocumentImportRequest(BaseModel):
    file_handle_id: str = Field(min_length=32, max_length=32)
    course_id: str | None = Field(default=None, min_length=1, max_length=64)
    title: str | None = Field(default=None, min_length=1, max_length=255)


class LearningNoteRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    body_markdown: str = Field(min_length=1, max_length=200_000)
    course_id: str | None = Field(default=None, min_length=1, max_length=64)
    unit_key: str | None = Field(default=None, min_length=1, max_length=64)
    objective_key: str | None = Field(default=None, min_length=1, max_length=128)
    session_id: str | None = Field(default=None, min_length=36, max_length=36)
    workspace_id: str | None = Field(default=None, min_length=36, max_length=36)


class LearningNoteUpdateRequest(LearningNoteRequest):
    expected_version: int = Field(ge=1)


class ReviewCompleteRequest(BaseModel):
    answer: str = Field(min_length=3, max_length=4000)


class RecoveryCauseRequest(BaseModel):
    cause: str = Field(
        pattern="^(schedule|environment|knowledge|health|unknown)$"
    )
    note: str | None = Field(default=None, max_length=1000)


class RecoveryApplyRequest(BaseModel):
    action: str = Field(
        pattern="^(resume_session|review_first|reduce_load|fix_environment)$"
    )


class ReportGenerationRequest(BaseModel):
    report_type: str = Field(default="progress", pattern="^(progress|recovery)$")


class LabRunRequest(BaseModel):
    snapshot_id: str = Field(min_length=36, max_length=36)
    reflection: str | None = Field(default=None, max_length=4000)


class TutorPreviewRequest(BaseModel):
    test_run_id: str = Field(min_length=36, max_length=36)
    expected: str = Field(min_length=3, max_length=2000)
    actual: str = Field(min_length=3, max_length=2000)
    attempted: str = Field(min_length=3, max_length=4000)
    error_hypothesis: str = Field(min_length=3, max_length=2000)


class TutorRequestJobRequest(BaseModel):
    preview_id: str = Field(min_length=36, max_length=36)
    manifest_hash: str = Field(min_length=64, max_length=64)
    hint_level: str = Field(
        default="diagnostic_questions",
        pattern="^(knowledge_recall|diagnostic_questions|structured_decomposition)$",
    )


class RestoreValidationRequest(BaseModel):
    backup_id: str = Field(min_length=36, max_length=36)


class Runtime:
    def __init__(self, settings: Settings):
        self.settings = settings
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        self.engine, self.db_info = initialize_database(settings.data_dir / "academy.db")
        self.learning = LearningService(self.engine)
        self.continuity = LearningContinuityService(self.engine, self.learning)
        self.materials = MaterialsService(self.engine, settings.data_dir)
        packaged_root = getattr(sys, "_MEIPASS", None)
        schema_path = (
            Path(packaged_root) / "course-schema" / "schema" / "1.0" / "course.schema.json"
            if isinstance(packaged_root, str)
            else Path(__file__).resolve().parents[3]
            / "packages"
            / "course-schema"
            / "schema"
            / "1.0"
            / "course.schema.json"
        )
        self.course_imports = CoursePackageImportService(
            self.engine,
            settings.data_dir,
            schema_path,
        )
        self.store = RuntimeStore(settings.data_dir / "m0-runtime.json")
        self.interrupted_jobs = self.store.reconcile_jobs()
        self.jobs = DemoJobService(self.store)
        self.labs = LabService(self.engine, settings.data_dir, self.store)
        self.labs.reconcile(self.interrupted_jobs)
        self.transfer_manager = TransferPreviewManager(settings.data_dir / "transfer-staging")
        for update in self.transfer_manager.reconcile(self.store.list_transfer_previews()):
            preview_id = update.pop("id")
            self.store.update_transfer_preview(preview_id, **update)
        self.transfer_manager.finalize_all_terminal()
        self.tutor = TutorService(
            self.engine,
            self.labs,
            self.transfer_manager,
            self.store,
        )
        self.backups = BackupService(
            self.engine,
            settings.data_dir,
            app_version=settings.app_version,
        )
        self.leases: dict[str, dict[str, Any]] = {}
        self.file_handles: dict[str, dict[str, Any]] = {}
        fixed_workspace_id = "m0-fixed"
        fixed_workspace_path = settings.data_dir / "workspaces" / fixed_workspace_id
        fixed_workspace_path.mkdir(parents=True, exist_ok=True)
        self.workspace_registry: dict[str, dict[str, str]] = {
            fixed_workspace_id: {"path": str(fixed_workspace_path)}
        }
        self.ready = True

    def sweep_credential_leases(self) -> int:
        cleared = 0
        now = datetime.now(timezone.utc)
        for lease in self.leases.values():
            if lease.get("secret") is None:
                continue
            job = self.jobs.get(lease["job_id"])
            if lease["expires_at"] <= now or not job or job["status"] in TERMINAL_STATUSES:
                lease["secret"] = None
                lease["consumed"] = True
                lease["revoked_at"] = now.isoformat()
                cleared += 1
        return cleared

    def sweep_transfer_previews(self) -> int:
        expired = self.transfer_manager.expire_due()
        for preview in expired:
            preview_id = preview.pop("id")
            self.store.update_transfer_preview(preview_id, **preview)
            self.transfer_manager.finalize(preview_id)
        return len(expired)

    async def shutdown(self) -> None:
        self.ready = False
        self.labs.shutdown()
        await self.jobs.shutdown()
        self.store.reconcile_jobs()
        for lease in self.leases.values():
            lease["secret"] = None
            lease["consumed"] = True
        self.engine.dispose()


_FILE_HANDLE_EXTENSIONS = {
    "course_package": {".academy-course", ".zip"},
    "user_document": {".pdf", ".md", ".txt"},
}


def _validate_file_handle(category: str, display_name: str, source_path: str | None) -> tuple[int, int] | None:
    extensions = _FILE_HANDLE_EXTENSIONS.get(category)
    if extensions is None:
        raise ValueError("unsupported file handle category")
    candidate = Path(source_path) if source_path else Path(display_name)
    if candidate.suffix.lower() not in extensions:
        raise ValueError("file type is not allowed for the selected category")
    if source_path is None:
        return None
    if not candidate.is_absolute() or candidate.is_symlink() or not candidate.is_file():
        raise ValueError("selected file is unavailable")
    metadata = candidate.stat()
    return metadata.st_size, metadata.st_mtime_ns


def _consume_file_handle(
    runtime_value: Runtime,
    handle_id: str,
    *,
    expected_category: str,
    require_source: bool = False,
) -> Path | None:
    handle = runtime_value.file_handles.get(handle_id)
    if (
        not handle
        or handle["consumed"]
        or handle["expires_at"] <= datetime.now(timezone.utc)
        or handle["category"] != expected_category
    ):
        raise ValueError("file handle is invalid, expired, consumed, or has the wrong category")
    try:
        current_signature = _validate_file_handle(
            handle["category"],
            handle["display_name"],
            handle["source_path"],
        )
    except (OSError, ValueError) as exc:
        handle["consumed"] = True
        raise ValueError("selected file is unavailable") from exc
    if current_signature != handle["source_signature"]:
        handle["consumed"] = True
        raise ValueError("selected file changed after registration")
    if require_source and not handle["source_path"]:
        handle["consumed"] = True
        raise ValueError("selected file path is unavailable")
    handle["consumed"] = True
    return Path(handle["source_path"]) if handle["source_path"] else None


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
        if getattr(sys, "_MEIPASS", None):
            print(
                f"academy-core bootstrap: initialization failed ({initialization_error}): {exc}",
                file=sys.stderr,
                flush=True,
            )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        maintenance_task: asyncio.Task[None] | None = None
        if runtime:
            async def maintain_runtime() -> None:
                interval = 0.05 if configured.test_mode else 1.0
                while True:
                    runtime.sweep_credential_leases()
                    runtime.sweep_transfer_previews()
                    await asyncio.sleep(interval)

            maintenance_task = asyncio.create_task(maintain_runtime())
            if configured.emit_ready:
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
        try:
            yield
        finally:
            if maintenance_task:
                maintenance_task.cancel()
                await asyncio.gather(maintenance_task, return_exceptions=True)
            if runtime:
                await runtime.shutdown()

    app = FastAPI(title="CS Academy Local Core", version=configured.api_version, docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.runtime = runtime
    app.state.settings = configured
    app.state.initialization_error = initialization_error
    app.state.shutdown_callback = None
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
            description="V1 本地 API 契约；高权限操作只通过窄化的 Tauri Command 暴露。",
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

    @app.get("/api/v1/settings")
    async def get_profile(request: Request):
        return require_runtime(request).learning.profile()

    @app.patch("/api/v1/settings")
    async def update_profile(request: Request, payload: ProfileUpdateRequest):
        try:
            ZoneInfo(payload.timezone)
        except ZoneInfoNotFoundError:
            return error_response(request, "TIMEZONE_INVALID", "时区名称无效。", status_code=400)
        return require_runtime(request).learning.update_profile(payload.timezone, payload.locale)

    @app.get("/api/v1/course-packages")
    async def list_courses(request: Request):
        runtime_value = require_runtime(request)
        return {
            "items": runtime_value.learning.courses(),
            "package_records": runtime_value.course_imports.list_records(),
        }

    @app.post("/api/v1/course-packages/import-jobs")
    async def import_course_package(request: Request, payload: CoursePackageImportRequest):
        runtime_value = require_runtime(request)
        try:
            source_path = _consume_file_handle(
                runtime_value,
                payload.file_handle_id,
                expected_category="course_package",
                require_source=True,
            )
            assert source_path is not None
            package_record = runtime_value.course_imports.import_archive(source_path)
        except ValueError:
            return error_response(
                request,
                "COURSE_PACKAGE_IMPORT_REJECTED",
                "课程包导入失败；请检查归档、锁文件和 Schema。",
                status_code=400,
            )
        return {
            "job_type": "course_package_import",
            "status": "completed",
            "package_record": package_record,
        }

    @app.get("/api/v1/course-packages/{package_record_id}")
    async def get_course_package(request: Request, package_record_id: str):
        try:
            return require_runtime(request).course_imports.get(package_record_id)
        except KeyError:
            return error_response(
                request,
                "COURSE_PACKAGE_NOT_FOUND",
                "课程包记录不存在。",
                status_code=404,
            )

    @app.get("/api/v1/course-packages/{package_record_id}/validation")
    async def get_course_package_validation(request: Request, package_record_id: str):
        try:
            record = require_runtime(request).course_imports.get(package_record_id)
        except KeyError:
            return error_response(
                request,
                "COURSE_PACKAGE_NOT_FOUND",
                "课程包记录不存在。",
                status_code=404,
            )
        return {
            "package_record_id": package_record_id,
            "status": record["lifecycle_status"],
            "content_hash": record["content_hash"],
            "lock_hash": record["lock_hash"],
            "file_count": record["file_count"],
            "warnings": record["warnings"],
        }

    @app.post("/api/v1/course-packages/{package_record_id}/trust-decisions")
    async def trust_course_package(
        request: Request,
        package_record_id: str,
        payload: CoursePackageTrustDecisionRequest,
    ):
        try:
            return require_runtime(request).course_imports.trust(
                package_record_id,
                payload.model_dump(exclude={"reason"}),
                reason=payload.reason,
            )
        except KeyError:
            return error_response(
                request,
                "COURSE_PACKAGE_NOT_FOUND",
                "课程包记录不存在。",
                status_code=404,
            )
        except ValueError as exc:
            return error_response(
                request,
                "COURSE_PACKAGE_TRUST_REJECTED",
                str(exc),
                status_code=409,
            )

    @app.post("/api/v1/course-packages/{package_record_id}/execution-authorizations")
    async def authorize_course_package_execution(request: Request, package_record_id: str):
        try:
            return require_runtime(request).course_imports.authorize_execution(package_record_id)
        except KeyError:
            return error_response(
                request,
                "COURSE_PACKAGE_NOT_FOUND",
                "课程包记录不存在。",
                status_code=404,
            )
        except ValueError as exc:
            return error_response(
                request,
                "COURSE_PACKAGE_EXECUTION_REJECTED",
                str(exc),
                status_code=409,
            )

    @app.post("/api/v1/course-packages/{package_record_id}/revoke-trust")
    async def revoke_course_package_trust(
        request: Request,
        package_record_id: str,
        payload: CoursePackageTrustRevocationRequest,
    ):
        try:
            return require_runtime(request).course_imports.revoke_trust(
                package_record_id,
                payload.reason,
            )
        except KeyError:
            return error_response(
                request,
                "COURSE_PACKAGE_NOT_FOUND",
                "课程包记录不存在。",
                status_code=404,
            )
        except ValueError as exc:
            return error_response(
                request,
                "COURSE_PACKAGE_REVOCATION_REJECTED",
                str(exc),
                status_code=409,
            )

    @app.post("/api/v1/enrollment-trials")
    async def create_enrollment(request: Request, payload: EnrollmentCreateRequest):
        try:
            return require_runtime(request).learning.enroll(payload.package_record_id, payload.role)
        except LearningNotFound:
            return error_response(request, "COURSE_NOT_FOUND", "课程不存在。", status_code=404)
        except LearningConflict as exc:
            return error_response(request, "ENROLLMENT_CONFLICT", str(exc), status_code=409)

    @app.get("/api/v1/enrollments")
    async def list_enrollments(request: Request):
        items = [
            item
            for item in require_runtime(request).learning.courses()
            if item.get("enrollment_id")
        ]
        return {"items": items}

    @app.get("/api/v1/enrollments/{enrollment_id}")
    async def get_enrollment(request: Request, enrollment_id: str):
        try:
            return require_runtime(request).learning.enrollment(enrollment_id)
        except LearningNotFound:
            return error_response(request, "ENROLLMENT_NOT_FOUND", "选课记录不存在。", status_code=404)

    async def transition_enrollment(
        request: Request,
        enrollment_id: str,
        payload: EnrollmentUpdateRequest,
        action: str,
    ):
        try:
            return require_runtime(request).learning.update_enrollment(
                enrollment_id,
                action,
                payload.expected_version,
            )
        except LearningNotFound:
            return error_response(request, "ENROLLMENT_NOT_FOUND", "选课记录不存在。", status_code=404)
        except LearningConflict as exc:
            return error_response(request, "ENROLLMENT_CONFLICT", str(exc), status_code=409)

    @app.post("/api/v1/enrollments/{enrollment_id}/activate")
    async def activate_enrollment(request: Request, enrollment_id: str, payload: EnrollmentUpdateRequest):
        return await transition_enrollment(request, enrollment_id, payload, "activate")

    @app.post("/api/v1/enrollments/{enrollment_id}/abandon-trial")
    async def abandon_trial(request: Request, enrollment_id: str, payload: EnrollmentUpdateRequest):
        return await transition_enrollment(request, enrollment_id, payload, "abandon_trial")

    @app.post("/api/v1/enrollments/{enrollment_id}/pause")
    async def pause_enrollment(request: Request, enrollment_id: str, payload: EnrollmentUpdateRequest):
        return await transition_enrollment(request, enrollment_id, payload, "pause")

    @app.post("/api/v1/enrollments/{enrollment_id}/resume")
    async def resume_enrollment(request: Request, enrollment_id: str, payload: EnrollmentUpdateRequest):
        return await transition_enrollment(request, enrollment_id, payload, "resume")

    @app.post("/api/v1/enrollments/{enrollment_id}/withdraw")
    async def withdraw_enrollment(request: Request, enrollment_id: str, payload: EnrollmentUpdateRequest):
        return await transition_enrollment(request, enrollment_id, payload, "withdraw")

    @app.post("/api/v1/enrollments/{enrollment_id}/complete")
    async def complete_enrollment(request: Request, enrollment_id: str, payload: EnrollmentUpdateRequest):
        return await transition_enrollment(request, enrollment_id, payload, "complete")

    @app.get("/api/v1/today/brief")
    async def get_today(request: Request):
        return require_runtime(request).learning.today()

    @app.get("/api/v1/recovery/status")
    async def get_recovery_status(request: Request):
        return require_runtime(request).learning.recovery_status()

    @app.post("/api/v1/recovery-cases")
    async def create_recovery_case(request: Request):
        try:
            return require_runtime(request).continuity.create_recovery_case()
        except ContinuityConflict as exc:
            return error_response(request, "RECOVERY_NOT_REQUIRED", str(exc), status_code=409)

    @app.get("/api/v1/recovery-cases/{case_id}")
    async def get_recovery_case(request: Request, case_id: str):
        try:
            return require_runtime(request).continuity.recovery_case(case_id)
        except ContinuityNotFound:
            return error_response(
                request,
                "RECOVERY_CASE_NOT_FOUND",
                "恢复案例不存在。",
                status_code=404,
            )

    @app.post("/api/v1/recovery-cases/{case_id}/cause")
    async def record_recovery_cause(
        request: Request,
        case_id: str,
        payload: RecoveryCauseRequest,
    ):
        try:
            return require_runtime(request).continuity.record_cause(
                case_id,
                payload.cause,
                payload.note,
            )
        except ContinuityNotFound:
            return error_response(
                request,
                "RECOVERY_CASE_NOT_FOUND",
                "恢复案例不存在。",
                status_code=404,
            )
        except ContinuityConflict as exc:
            return error_response(request, "RECOVERY_CASE_CONFLICT", str(exc), status_code=409)

    @app.post("/api/v1/recovery-cases/{case_id}/diagnostic-jobs")
    async def diagnose_recovery_case(request: Request, case_id: str):
        try:
            return require_runtime(request).continuity.diagnose(case_id)
        except ContinuityNotFound:
            return error_response(
                request,
                "RECOVERY_CASE_NOT_FOUND",
                "恢复案例不存在。",
                status_code=404,
            )
        except ContinuityConflict as exc:
            return error_response(request, "RECOVERY_CASE_CONFLICT", str(exc), status_code=409)

    @app.post("/api/v1/recovery-cases/{case_id}/apply")
    async def apply_recovery_case(
        request: Request,
        case_id: str,
        payload: RecoveryApplyRequest,
    ):
        try:
            return require_runtime(request).continuity.apply(case_id, payload.action)
        except ContinuityNotFound:
            return error_response(
                request,
                "RECOVERY_CASE_NOT_FOUND",
                "恢复案例不存在。",
                status_code=404,
            )
        except ContinuityConflict as exc:
            return error_response(request, "RECOVERY_CASE_CONFLICT", str(exc), status_code=409)

    @app.post("/api/v1/study-sessions")
    async def start_session(request: Request, payload: SessionStartRequest):
        try:
            learning = require_runtime(request).learning
            session, resumed = learning.start_or_resume_session(payload.task_id)
            return {"session": learning.session(session["id"]), "resumed": resumed}
        except LearningConflict as exc:
            return error_response(request, "SESSION_CONFLICT", str(exc), status_code=409)

    @app.get("/api/v1/study-sessions/{session_id}")
    async def get_session(request: Request, session_id: str):
        try:
            return require_runtime(request).learning.session(session_id)
        except LearningNotFound:
            return error_response(request, "SESSION_NOT_FOUND", "学习会话不存在。", status_code=404)

    @app.post("/api/v1/study-sessions/{session_id}/stages/{stage_key}/start")
    async def save_session(
        request: Request,
        session_id: str,
        stage_key: str,
        payload: SessionSaveRequest,
    ):
        if stage_key != payload.stage:
            return error_response(request, "SESSION_STAGE_MISMATCH", "学习阶段不一致。", status_code=409)
        try:
            return require_runtime(request).learning.save_session(
                session_id,
                payload.stage,
                payload.resume,
            )
        except LearningConflict as exc:
            return error_response(request, "SESSION_CONFLICT", str(exc), status_code=409)

    @app.post("/api/v1/study-sessions/{session_id}/complete")
    async def complete_session(request: Request, session_id: str, payload: SessionCompleteRequest):
        try:
            return require_runtime(request).learning.complete_session(session_id, payload.reflection)
        except LearningNotFound:
            return error_response(request, "SESSION_NOT_FOUND", "学习会话不存在。", status_code=404)
        except LearningConflict as exc:
            return error_response(request, "SESSION_CONFLICT", str(exc), status_code=409)

    @app.post("/api/v1/study-sessions/{session_id}/stages/{stage_key}/complete")
    async def complete_session_stage(
        request: Request,
        session_id: str,
        stage_key: str,
        payload: SessionStageCompleteRequest,
    ):
        try:
            return require_runtime(request).learning.complete_stage(
                session_id,
                stage_key,
                payload.response,
            )
        except LearningNotFound:
            return error_response(request, "SESSION_NOT_FOUND", "学习会话不存在。", status_code=404)
        except LearningConflict as exc:
            return error_response(request, "SESSION_CONFLICT", str(exc), status_code=409)

    @app.post("/api/v1/assessment-items/{assessment_item_id}/attempts")
    async def submit_assessment_attempt(
        request: Request,
        assessment_item_id: str,
        payload: AssessmentAttemptRequest,
    ):
        try:
            return require_runtime(request).learning.submit_assessment(
                payload.session_id,
                assessment_item_id,
                payload.answer,
            )
        except LearningNotFound:
            return error_response(request, "SESSION_NOT_FOUND", "学习会话不存在。", status_code=404)
        except LearningConflict as exc:
            return error_response(request, "ASSESSMENT_INVALID", str(exc), status_code=409)

    @app.get("/api/v1/quick-notes")
    async def list_notes(request: Request):
        return {"items": require_runtime(request).learning.notes()}

    @app.post("/api/v1/quick-notes")
    async def create_note(request: Request, payload: QuickNoteRequest):
        try:
            return require_runtime(request).learning.add_note(payload.body, payload.session_id)
        except LearningConflict as exc:
            return error_response(request, "NOTE_INVALID", str(exc), status_code=400)

    @app.get("/api/v1/user-documents")
    async def list_user_documents(
        request: Request,
        query: str | None = None,
        course_id: str | None = None,
    ):
        try:
            return {
                "items": require_runtime(request).materials.documents(
                    query=query,
                    course_id=course_id,
                )
            }
        except MaterialsRejected as exc:
            return error_response(request, "DOCUMENT_QUERY_INVALID", str(exc), status_code=400)

    @app.post("/api/v1/user-documents/import-jobs")
    async def import_user_document(
        request: Request,
        payload: UserDocumentImportRequest,
    ):
        runtime_value = require_runtime(request)
        try:
            source_path = _consume_file_handle(
                runtime_value,
                payload.file_handle_id,
                expected_category="user_document",
                require_source=True,
            )
            assert source_path is not None
            document = runtime_value.materials.import_document(
                source_path,
                course_id=payload.course_id,
                title=payload.title,
            )
        except MaterialsConflict as exc:
            return error_response(
                request,
                "DOCUMENT_ASSOCIATION_INVALID",
                str(exc),
                status_code=409,
            )
        except (MaterialsRejected, OSError) as exc:
            message = str(exc) if isinstance(exc, MaterialsRejected) else "教材文件无法读取。"
            return error_response(
                request,
                "DOCUMENT_IMPORT_REJECTED",
                message,
                status_code=400,
            )
        except ValueError:
            return error_response(
                request,
                "DOCUMENT_HANDLE_INVALID",
                "教材文件句柄无效、已过期或已消费。",
                status_code=400,
            )
        return {
            "job_type": "user_document_import",
            "status": "completed",
            "document": document,
        }

    @app.get("/api/v1/user-documents/{document_id}")
    async def get_user_document(request: Request, document_id: str):
        try:
            return require_runtime(request).materials.document(document_id)
        except MaterialsNotFound:
            return error_response(
                request,
                "DOCUMENT_NOT_FOUND",
                "教材不存在。",
                status_code=404,
            )

    @app.get("/api/v1/user-documents/{document_id}/locators")
    async def get_document_locators(
        request: Request,
        document_id: str,
        query: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ):
        try:
            return {
                "items": require_runtime(request).materials.locators(
                    document_id,
                    query=query,
                    offset=offset,
                    limit=limit,
                )
            }
        except MaterialsNotFound:
            return error_response(
                request,
                "DOCUMENT_NOT_FOUND",
                "教材不存在。",
                status_code=404,
            )
        except MaterialsRejected as exc:
            return error_response(request, "DOCUMENT_QUERY_INVALID", str(exc), status_code=400)

    @app.get("/api/v1/learning-notes")
    async def list_learning_notes(
        request: Request,
        course_id: str | None = None,
    ):
        return {
            "items": require_runtime(request).materials.learning_notes(
                course_id=course_id,
            )
        }

    @app.post("/api/v1/learning-notes")
    async def create_learning_note(
        request: Request,
        payload: LearningNoteRequest,
    ):
        try:
            return require_runtime(request).materials.add_learning_note(
                **payload.model_dump(),
            )
        except MaterialsConflict as exc:
            return error_response(
                request,
                "LEARNING_NOTE_ASSOCIATION_INVALID",
                str(exc),
                status_code=409,
            )
        except MaterialsRejected as exc:
            return error_response(
                request,
                "LEARNING_NOTE_INVALID",
                str(exc),
                status_code=400,
            )

    @app.patch("/api/v1/learning-notes/{note_id}")
    async def update_learning_note(
        request: Request,
        note_id: str,
        payload: LearningNoteUpdateRequest,
    ):
        try:
            return require_runtime(request).materials.update_learning_note(
                note_id,
                **payload.model_dump(),
            )
        except MaterialsNotFound:
            return error_response(
                request,
                "LEARNING_NOTE_NOT_FOUND",
                "学习笔记不存在。",
                status_code=404,
            )
        except MaterialsConflict as exc:
            return error_response(
                request,
                "LEARNING_NOTE_CONFLICT",
                str(exc),
                status_code=409,
            )
        except MaterialsRejected as exc:
            return error_response(
                request,
                "LEARNING_NOTE_INVALID",
                str(exc),
                status_code=400,
            )

    @app.get("/api/v1/reviews/today")
    async def list_reviews(request: Request):
        return {"items": require_runtime(request).learning.reviews()}

    @app.post("/api/v1/reviews/{review_id}/complete")
    async def complete_review(request: Request, review_id: str, payload: ReviewCompleteRequest):
        try:
            return require_runtime(request).learning.complete_review(review_id, payload.answer)
        except LearningNotFound:
            return error_response(request, "REVIEW_NOT_FOUND", "复习任务不存在。", status_code=404)
        except LearningConflict as exc:
            return error_response(request, "REVIEW_INVALID", str(exc), status_code=400)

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
            if runtime_value.labs.owns_job(job_id):
                return runtime_value.labs.cancel_job(job_id)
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
                    if job and job["status"] in TERMINAL_STATUSES:
                        break
                    await asyncio.sleep(0.01)

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    @app.post("/bridge/v1/credential-leases")
    async def create_credential_lease(request: Request, payload: CredentialLeaseRequest):
        runtime_value = require_runtime(request)
        runtime_value.sweep_credential_leases()
        job = runtime_value.jobs.get(payload.job_id)
        if not job:
            return error_response(request, "JOB_NOT_FOUND", "任务不存在。", status_code=404)
        if job["status"] in TERMINAL_STATUSES:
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
        runtime_value.sweep_credential_leases()
        lease = runtime_value.leases.get(lease_id)
        if not lease:
            return error_response(request, "CREDENTIAL_LEASE_INVALID", "凭据租约无效或已消费。", status_code=409)
        if lease["consumed"] or lease["expires_at"] <= datetime.now(timezone.utc):
            lease["consumed"] = True
            lease["secret"] = None
            return error_response(request, "CREDENTIAL_LEASE_INVALID", "凭据租约无效或已消费。", status_code=409)
        job = runtime_value.jobs.get(lease["job_id"])
        if not job or job["status"] in TERMINAL_STATUSES:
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
        try:
            source_signature = _validate_file_handle(
                payload.category,
                payload.display_name,
                source_path,
            )
        except (OSError, ValueError):
            return error_response(request, "FILE_HANDLE_INVALID", "选择的文件类型或路径不可用。", status_code=400)
        handle_id = secrets.token_hex(16)
        runtime_value.file_handles[handle_id] = {
            "category": payload.category,
            "display_name": payload.display_name,
            "source_path": source_path,
            "source_signature": source_signature,
            "expires_at": datetime.now(timezone.utc) + timedelta(seconds=payload.expires_in_seconds),
            "consumed": False,
        }
        return {"file_handle_id": handle_id, "expires_in_seconds": payload.expires_in_seconds}

    @app.post("/bridge/v1/file-handles/{handle_id}/consume")
    async def consume_file_handle(request: Request, handle_id: str):
        runtime_value = require_runtime(request)
        try:
            handle = runtime_value.file_handles.get(handle_id)
            if not handle:
                raise ValueError("file handle does not exist")
            _consume_file_handle(
                runtime_value,
                handle_id,
                expected_category=handle["category"],
            )
        except ValueError:
            return error_response(request, "FILE_HANDLE_INVALID", "所选文件已变化，请重新选择。", status_code=409)
        return {
            "file_handle_id": handle_id,
            "category": handle["category"],
            "display_name": handle["display_name"],
            "consumed": True,
        }

    @app.get("/bridge/v1/workspaces/{workspace_id}/editor-intent")
    async def editor_intent(request: Request, workspace_id: str):
        runtime_value = require_runtime(request)
        if workspace_id in runtime_value.workspace_registry:
            workspace_path = Path(runtime_value.workspace_registry[workspace_id]["path"])
        else:
            try:
                workspace_path = runtime_value.labs.resolve_workspace_path(workspace_id)
            except (LabNotFound, LabConflict):
                return error_response(request, "WORKSPACE_NOT_REGISTERED", "工作区未登记。", status_code=404)
        return {
            "workspace_id": workspace_id,
            "program": "code",
            "intent": "open_registered_workspace",
            "workspace_path": str(workspace_path),
        }

    @app.get("/api/v1/lab-definitions")
    async def list_lab_definitions(request: Request):
        return {"items": require_runtime(request).labs.definitions()}

    @app.post("/api/v1/lab-definitions/{lab_definition_id}/workspaces")
    async def create_lab_workspace(request: Request, lab_definition_id: str):
        try:
            return require_runtime(request).labs.create_workspace(lab_definition_id)
        except LabNotFound:
            return error_response(request, "LAB_NOT_FOUND", "实验定义不存在。", status_code=404)

    @app.get("/api/v1/lab-workspaces/{workspace_id}")
    async def get_lab_workspace(request: Request, workspace_id: str):
        try:
            return require_runtime(request).labs.workspace(workspace_id)
        except LabNotFound:
            return error_response(request, "WORKSPACE_NOT_FOUND", "实验工作区不存在。", status_code=404)

    @app.post("/api/v1/lab-workspaces/{workspace_id}/snapshots")
    async def create_workspace_snapshot(request: Request, workspace_id: str):
        try:
            return require_runtime(request).labs.create_snapshot(workspace_id)
        except LabNotFound:
            return error_response(request, "WORKSPACE_NOT_FOUND", "实验工作区不存在。", status_code=404)
        except LabConflict as exc:
            return error_response(request, "SNAPSHOT_REJECTED", str(exc), status_code=409)

    @app.get("/api/v1/lab-workspaces/{workspace_id}/snapshots")
    async def list_workspace_snapshots(request: Request, workspace_id: str):
        try:
            return {"items": require_runtime(request).labs.snapshots(workspace_id)}
        except LabNotFound:
            return error_response(request, "WORKSPACE_NOT_FOUND", "实验工作区不存在。", status_code=404)

    async def start_lab_run(
        request: Request,
        workspace_id: str,
        payload: LabRunRequest,
        kind: str,
    ):
        try:
            return require_runtime(request).labs.start_run(
                workspace_id,
                payload.snapshot_id,
                kind=kind,
                reflection=payload.reflection,
                idempotency_key=request.headers.get("idempotency-key"),
            )
        except LabNotFound:
            return error_response(request, "LAB_RESOURCE_NOT_FOUND", "实验工作区或快照不存在。", status_code=404)
        except LabConflict as exc:
            return error_response(request, "LAB_RUN_REJECTED", str(exc), status_code=409)
        except RunnerUnavailable as exc:
            return error_response(request, "RUNNER_UNAVAILABLE", str(exc), status_code=503)
        except IdempotencyKeyReusedError:
            return error_response(
                request,
                "IDEMPOTENCY_KEY_REUSED",
                "幂等键已用于不同的实验请求。",
                status_code=409,
            )
        except RuntimeError:
            return error_response(request, "RUNNER_START_FAILED", "实验运行器启动失败。", status_code=503)

    @app.post("/api/v1/lab-workspaces/{workspace_id}/run-jobs")
    async def create_lab_run_job(request: Request, workspace_id: str, payload: LabRunRequest):
        return await start_lab_run(request, workspace_id, payload, "run")

    @app.post("/api/v1/lab-workspaces/{workspace_id}/test-run-jobs")
    async def create_lab_test_job(request: Request, workspace_id: str, payload: LabRunRequest):
        return await start_lab_run(request, workspace_id, payload, "test")

    @app.get("/api/v1/test-runs/{test_run_id}")
    async def get_test_run(request: Request, test_run_id: str):
        try:
            return require_runtime(request).labs.test_run(test_run_id)
        except LabNotFound:
            return error_response(request, "TEST_RUN_NOT_FOUND", "测试运行不存在。", status_code=404)

    @app.get("/api/v1/test-runs/{test_run_id}/cases")
    async def get_test_run_cases(request: Request, test_run_id: str):
        try:
            return {"items": require_runtime(request).labs.test_cases(test_run_id)}
        except LabNotFound:
            return error_response(request, "TEST_RUN_NOT_FOUND", "测试运行不存在。", status_code=404)

    @app.get("/api/v1/test-runs/{test_run_id}/notebook-output")
    async def get_notebook_output(request: Request, test_run_id: str):
        try:
            return require_runtime(request).labs.notebook_output(test_run_id)
        except LabNotFound:
            return error_response(request, "TEST_RUN_NOT_FOUND", "测试运行不存在。", status_code=404)
        except LabConflict as exc:
            return error_response(request, "NOTEBOOK_OUTPUT_UNAVAILABLE", str(exc), status_code=409)

    @app.get("/api/v1/settings/ai-providers")
    async def get_ai_provider_settings(request: Request):
        return require_runtime(request).tutor.provider_settings()

    @app.post("/api/v1/lab-workspaces/{workspace_id}/tutor-previews")
    async def create_tutor_preview(
        request: Request,
        workspace_id: str,
        payload: TutorPreviewRequest,
    ):
        try:
            return require_runtime(request).tutor.create_preview(
                workspace_id=workspace_id,
                test_run_id=payload.test_run_id,
                expected=payload.expected,
                actual=payload.actual,
                attempted=payload.attempted,
                error_hypothesis=payload.error_hypothesis,
            )
        except (TutorRejected, LabNotFound, LabConflict) as exc:
            return error_response(request, "TUTOR_CONTEXT_REJECTED", str(exc), status_code=409)

    @app.post("/api/v1/tutor-request-jobs")
    async def create_tutor_request_job(request: Request, payload: TutorRequestJobRequest):
        try:
            return require_runtime(request).tutor.request_hint(
                preview_id=payload.preview_id,
                manifest_hash=payload.manifest_hash,
                hint_level=payload.hint_level,
            )
        except TutorRejected as exc:
            return error_response(request, "TUTOR_REQUEST_REJECTED", str(exc), status_code=409)

    @app.get("/api/v1/tutor-requests/{request_id}")
    async def get_tutor_request(request: Request, request_id: str):
        try:
            return require_runtime(request).tutor.get_request(request_id)
        except TutorRejected:
            return error_response(request, "TUTOR_REQUEST_NOT_FOUND", "私教请求不存在。", status_code=404)

    @app.post("/api/v1/backup-jobs")
    async def create_backup_job(request: Request):
        try:
            return require_runtime(request).backups.create()
        except (BackupRejected, OSError, sqlite3.Error):
            return error_response(request, "BACKUP_FAILED", "核心备份创建失败。", status_code=500)

    @app.get("/api/v1/backups")
    async def list_backups(request: Request):
        return {"items": require_runtime(request).backups.list()}

    @app.post("/api/v1/restore-validation-jobs")
    async def validate_restore(request: Request, payload: RestoreValidationRequest):
        try:
            return require_runtime(request).backups.validate(payload.backup_id)
        except BackupRejected as exc:
            return error_response(request, "RESTORE_VALIDATION_FAILED", str(exc), status_code=409)

    @app.get("/api/v1/mastery")
    async def get_mastery(request: Request):
        return require_runtime(request).continuity.mastery()

    @app.post("/api/v1/report-generation-jobs")
    async def generate_report(request: Request, payload: ReportGenerationRequest):
        try:
            return require_runtime(request).continuity.generate_report(
                payload.report_type,
                idempotency_key=request.headers.get("idempotency-key"),
            )
        except ContinuityConflict as exc:
            code = (
                "IDEMPOTENCY_KEY_REUSED"
                if "幂等键" in str(exc)
                else "REPORT_GENERATION_REJECTED"
            )
            return error_response(request, code, str(exc), status_code=409)

    @app.get("/api/v1/reports/{report_id}")
    async def get_report(request: Request, report_id: str):
        try:
            return require_runtime(request).continuity.report(report_id)
        except ContinuityNotFound:
            return error_response(request, "REPORT_NOT_FOUND", "学习报告不存在。", status_code=404)

    @app.get("/api/v1/reports/{report_id}/markdown")
    async def get_report_markdown(request: Request, report_id: str):
        try:
            markdown = require_runtime(request).continuity.report_markdown(report_id)
        except ContinuityNotFound:
            return error_response(request, "REPORT_NOT_FOUND", "学习报告不存在。", status_code=404)
        return PlainTextResponse(
            markdown,
            media_type="text/markdown",
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/v1/privacy/data-inventory")
    async def privacy_data_inventory(request: Request):
        runtime_value = require_runtime(request)
        with runtime_value.engine.connect() as connection:
            counts = {
                "learning_sessions": int(
                    connection.execute(text("SELECT COUNT(*) FROM learning_sessions")).scalar_one()
                ),
                "quick_notes": int(
                    connection.execute(text("SELECT COUNT(*) FROM quick_notes")).scalar_one()
                ),
                "user_documents": int(
                    connection.execute(text("SELECT COUNT(*) FROM user_documents")).scalar_one()
                ),
                "document_locators": int(
                    connection.execute(text("SELECT COUNT(*) FROM document_locators")).scalar_one()
                ),
                "learning_notes": int(
                    connection.execute(text("SELECT COUNT(*) FROM learning_notes")).scalar_one()
                ),
                "mastery_evidence": int(
                    connection.execute(text("SELECT COUNT(*) FROM mastery_evidence")).scalar_one()
                ),
                "workspace_snapshots": int(
                    connection.execute(text("SELECT COUNT(*) FROM workspace_snapshots")).scalar_one()
                ),
                "test_runs": int(
                    connection.execute(text("SELECT COUNT(*) FROM test_runs")).scalar_one()
                ),
                "tutor_requests": int(
                    connection.execute(text("SELECT COUNT(*) FROM tutor_requests")).scalar_one()
                ),
            }
        return {
            "storage": "local_only",
            "counts": counts,
            "backup_count": len(runtime_value.backups.list()),
            "external_not_backed_up": ["workspaces", "course-packages"],
        }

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
        if not runtime_value.store.get_transfer_preview(preview_id):
            return error_response(request, "TRANSFER_PREVIEW_NOT_FOUND", "发送预览不存在。", status_code=404)
        try:
            preview = runtime_value.transfer_manager.approve(preview_id)
        except (KeyError, ValueError):
            current = runtime_value.transfer_manager.get_public(preview_id)
            if current:
                current_id = current.pop("id")
                runtime_value.store.update_transfer_preview(current_id, **current)
                if current.get("status") in {"expired", "invalidated", "consumed"}:
                    runtime_value.transfer_manager.finalize(preview_id)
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
            current = runtime_value.transfer_manager.get_public(preview_id)
            if current:
                current_id = current.pop("id")
                runtime_value.store.update_transfer_preview(current_id, **current)
                if current.get("status") in {"expired", "invalidated", "consumed"}:
                    runtime_value.transfer_manager.finalize(preview_id)
            return error_response(request, "TRANSFER_PREVIEW_CONSUMED", "发送预览已失效或已消费。", status_code=409)
        runtime_value.store.update_transfer_preview(preview_id, status="consumed", consumed_at=utc_now())
        runtime_value.transfer_manager.finalize(preview_id)
        return {"preview_id": preview_id, "status": "consumed", "item_count": len(contents)}

    @app.post("/bridge/v1/system/shutdown")
    async def request_shutdown(request: Request):
        callback = request.app.state.shutdown_callback
        if callback is not None:
            asyncio.get_running_loop().call_later(0.05, callback)
        return {"status": "stopping"}

    return app


app = (
    create_app()
    if __name__ != "__main__" and __import__("os").environ.get("ACADEMY_PACKAGED_ENTRY") != "1"
    else None
)


def run() -> None:
    settings = Settings.from_env()
    if settings.port == 0:
        settings = Settings(**{**settings.__dict__, "port": _free_port(settings.host)})
    application = create_app(settings)
    server = uvicorn.Server(
        uvicorn.Config(
            application,
            host=settings.host,
            port=settings.port,
            log_level="warning",
            access_log=False,
        )
    )
    application.state.shutdown_callback = lambda: setattr(server, "should_exit", True)
    server.run()


if __name__ == "__main__":
    run()

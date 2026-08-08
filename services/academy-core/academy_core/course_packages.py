from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import shutil
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import Any
from zipfile import BadZipFile, ZipFile, ZipInfo

import yaml
from jsonschema import Draft202012Validator
from sqlalchemy import Engine, text


class PackageLifecycle(StrEnum):
    IMPORTED = "Imported"
    VALIDATED = "Validated"
    TRUSTED = "Trusted"
    EXECUTABLE = "Executable"
    ACTIVE = "Active"
    REJECTED = "Rejected"


RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {
    f"COM{i}" for i in range(1, 10)
} | {f"LPT{i}" for i in range(1, 10)}
ENTITY_COLLECTIONS = {
    "objectives": "objective",
    "units": "unit",
    "lessons": "lesson",
    "resources": "resource",
    "assessment_groups": "assessment-group",
    "assessment_items": "assessment-item",
    "labs": "lab",
    "environments": "environment",
    "rubrics": "rubric",
    "tutor_policies": "tutor-policy",
    "visualizations": "visualization",
}
ENTITY_ID_PATTERN = re.compile(r"^[a-z][a-z0-9-]{1,63}$")
COURSE_REF_PATTERN = re.compile(r"^course://([a-z-]+)/([a-z][a-z0-9-]{1,63})$")
EXECUTION_POLICY_VERSION = "course-execution-policy-v1"
REGISTERED_CAPABILITIES = {
    "algorithm.array-state.v1",
    "algorithm.graph-traversal.v1",
    "python.execution-trace.v1",
    "ml.training-metrics.v1",
}


def _definition_id(record_id: str, entity_type: str, entity_id: str) -> str:
    digest = hashlib.sha256(f"{record_id}:{entity_type}:{entity_id}".encode("utf-8")).hexdigest()
    return f"pkg-{digest[:32]}"


def _definition_hash(value: dict[str, Any]) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _course_ref_parts(value: str, expected_type: str) -> str:
    match = COURSE_REF_PATTERN.fullmatch(value)
    if not match or match.group(1) != expected_type:
        raise ValueError(f"expected course://{expected_type}/... reference")
    return match.group(2)


def _package_entities(files: dict[str, bytes]) -> dict[tuple[str, str], dict[str, Any]]:
    entities: dict[tuple[str, str], dict[str, Any]] = {}
    for path, content in sorted(files.items()):
        if not path.endswith((".yaml", ".yml")):
            continue
        document = yaml.safe_load(content.decode("utf-8"))
        if not isinstance(document, dict):
            continue
        for collection_name, entity_type in ENTITY_COLLECTIONS.items():
            collection = document.get(collection_name, [])
            if not isinstance(collection, list):
                continue
            for item in collection:
                if isinstance(item, dict) and isinstance(item.get("id"), str):
                    entities[(entity_type, item["id"])] = item
    return entities


def _expand_package_globs(
    files: dict[str, bytes],
    root: str,
    patterns: list[str],
) -> list[str]:
    prefix = root.rstrip("/") + "/"
    candidates = [
        path[len(prefix) :]
        for path in files
        if path.startswith(prefix) and path != prefix
    ]
    selected = {
        candidate
        for candidate in candidates
        if any(fnmatchcase(candidate, pattern) for pattern in patterns)
    }
    return sorted(selected)


def _normalized_collision_key(path: str) -> str:
    return unicodedata.normalize("NFC", path).casefold()


def validate_relative_path(path: str) -> None:
    if not path or "\x00" in path or path.startswith(("/", "\\", "//")):
        raise ValueError("absolute, UNC or NUL paths are forbidden")
    if ":" in path or "\\" in path:
        raise ValueError("drive, ADS or backslash paths are forbidden")
    normalized = posixpath.normpath(path)
    if normalized != path or normalized == "." or ".." in PurePosixPath(path).parts:
        raise ValueError("dot segments are forbidden")
    for part in PurePosixPath(path).parts:
        if part.endswith((".", " ")) or part.split(".", 1)[0].upper() in RESERVED_NAMES:
            raise ValueError("Windows reserved or ambiguous path segment")
    if len(path) > 240:
        raise ValueError("normalized path is too long")


def _is_symlink(info: ZipInfo) -> bool:
    return (info.external_attr >> 16) & 0o170000 == 0o120000


@dataclass(frozen=True)
class PackageValidation:
    package_id: str
    lifecycle: PackageLifecycle
    content_hash: str
    files: tuple[str, ...]
    warnings: tuple[str, ...] = ()


def package_content_hash(files: dict[str, bytes]) -> str:
    entries: list[bytes] = []
    for path in sorted(files, key=lambda value: value.encode("utf-8")):
        if path == "package.lock":
            continue
        digest = hashlib.sha256(files[path]).hexdigest()
        entries.append(path.encode("utf-8") + b"\0" + digest.encode("ascii") + b"\n")
    return hashlib.sha256(b"".join(entries)).hexdigest()


def package_file_records(files: dict[str, bytes]) -> list[dict[str, str | int]]:
    return [
        {
            "path": path,
            "sha256": hashlib.sha256(content).hexdigest(),
            "size_bytes": len(content),
        }
        for path, content in sorted(files.items(), key=lambda item: item[0].encode("utf-8"))
        if path != "package.lock"
    ]


def package_lock_hash(lock_document: dict[str, Any]) -> str:
    hash_input = {key: value for key, value in lock_document.items() if key != "lock_hash"}
    canonical = json.dumps(
        hash_input,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _validate_package_semantics(
    document: dict[str, Any],
    content_files: dict[str, bytes],
) -> list[str]:
    warnings: list[str] = []
    parsed_documents: list[tuple[str, dict[str, Any]]] = [("course.yaml", document)]
    for path, content in content_files.items():
        if path == "course.yaml" or not path.endswith((".yaml", ".yml")):
            continue
        try:
            parsed = yaml.safe_load(content.decode("utf-8"))
        except (UnicodeDecodeError, yaml.YAMLError) as exc:
            raise ValueError(f"YAML file is unreadable or invalid: {path}") from exc
        if not isinstance(parsed, dict):
            raise ValueError(f"YAML file must contain an object: {path}")
        parsed_documents.append((path, parsed))

    entities: dict[tuple[str, str], str] = {}
    for path, parsed in parsed_documents:
        for collection_name, entity_type in ENTITY_COLLECTIONS.items():
            if collection_name not in parsed:
                continue
            collection = parsed[collection_name]
            if not isinstance(collection, list):
                raise ValueError(f"{collection_name} must contain a list: {path}")
            for item in collection:
                if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                    raise ValueError(f"{collection_name} item is missing an id: {path}")
                entity_id = item["id"]
                if not ENTITY_ID_PATTERN.fullmatch(entity_id):
                    raise ValueError(f"invalid {entity_type} id: {entity_id}")
                key = (entity_type, entity_id)
                if key in entities:
                    raise ValueError(
                        f"duplicate {entity_type} id {entity_id}: {entities[key]} and {path}"
                    )
                entities[key] = path

    allowed_stages = {
        "resume",
        "retrieval",
        "instruction",
        "practice",
        "lab",
        "assessment",
        "reflection",
        "review",
    }
    for path, parsed in parsed_documents:
        for lesson in parsed.get("lessons", []):
            stages = lesson.get("stages", [])
            if not isinstance(stages, list) or not stages:
                raise ValueError(f"lesson stages are missing: {path}")
            stage_keys = [stage.get("key") for stage in stages if isinstance(stage, dict)]
            if (
                len(stage_keys) != len(stages)
                or len(set(stage_keys)) != len(stage_keys)
                or any(stage_key not in allowed_stages for stage_key in stage_keys)
            ):
                raise ValueError(f"lesson stages are invalid or duplicated: {path}")
        for assessment in parsed.get("assessment_items", []):
            item_type = assessment.get("type")
            if item_type == "single_choice":
                option_ids = [
                    option.get("id")
                    for option in assessment.get("options", [])
                    if isinstance(option, dict)
                ]
                if (
                    not option_ids
                    or len(set(option_ids)) != len(option_ids)
                    or assessment.get("correct_option_id") not in option_ids
                ):
                    raise ValueError(f"single-choice assessment is not deterministically gradable: {path}")
            elif item_type == "multiple_choice":
                option_ids = {
                    option.get("id")
                    for option in assessment.get("options", [])
                    if isinstance(option, dict)
                }
                correct_ids = assessment.get("correct_option_ids", [])
                if (
                    not option_ids
                    or not isinstance(correct_ids, list)
                    or not correct_ids
                    or not set(correct_ids) <= option_ids
                ):
                    raise ValueError(
                        f"multiple-choice assessment is not deterministically gradable: {path}"
                    )
            elif item_type in {"short_text", "structured_text"}:
                minimum = assessment.get("minimum_characters")
                if not isinstance(minimum, int) or minimum < 1 or minimum > 4000:
                    raise ValueError(f"text assessment minimum is invalid: {path}")
            elif item_type == "true_false":
                if not isinstance(assessment.get("correct_answer"), bool):
                    raise ValueError(f"true-false assessment is not deterministically gradable: {path}")

    def walk(value: Any, *, key_name: str | None = None) -> None:
        if isinstance(value, dict):
            for child_key, child in value.items():
                if (
                    isinstance(child, str)
                    and (
                        child_key == "path"
                        or child_key.endswith("_path")
                        or child_key.endswith("_dir")
                    )
                ):
                    validate_relative_path(child)
                walk(child, key_name=child_key)
            return
        if isinstance(value, list):
            for child in value:
                walk(child, key_name=key_name)
            return
        if not isinstance(value, str) or not value.startswith("course://"):
            return
        match = COURSE_REF_PATTERN.fullmatch(value)
        if not match:
            raise ValueError(f"invalid CourseRef: {value}")
        entity_type, entity_id = match.groups()
        if entity_type not in ENTITY_COLLECTIONS.values():
            raise ValueError(f"unknown CourseRef entity type: {entity_type}")
        if (entity_type, entity_id) not in entities:
            raise ValueError(f"CourseRef target not found: {value}")

    for _, parsed in parsed_documents:
        walk(parsed)
    sources_path = document.get("source", {}).get("sources_path")
    if sources_path:
        if sources_path not in content_files:
            raise ValueError(f"source catalog missing: {sources_path}")
        sources_document = next(
            parsed for path, parsed in parsed_documents if path == sources_path
        )
        sources = sources_document.get("sources")
        if not isinstance(sources, list):
            raise ValueError("sources.yaml must contain a sources list")
        source_ids: set[str] = set()
        for source in sources:
            if not isinstance(source, dict):
                raise ValueError("source item must contain an object")
            missing = {
                key
                for key in ("id", "type", "title", "url", "accessed_at", "license")
                if key not in source
            }
            if missing:
                raise ValueError(f"source item is missing fields: {sorted(missing)}")
            if source["id"] in source_ids:
                raise ValueError(f"duplicate source id: {source['id']}")
            source_ids.add(source["id"])
            if not isinstance(source["url"], str) or not source["url"].startswith("https://"):
                raise ValueError(f"source URL must use HTTPS: {source['id']}")
            license_value = source["license"]
            if not isinstance(license_value, dict) or not isinstance(
                license_value.get("status"), str
            ):
                raise ValueError(f"source license is invalid: {source['id']}")
            if license_value["status"] == "reviewed":
                reviewed_missing = {
                    key
                    for key in ("reviewed_by", "reviewed_at", "evidence", "allowed_use")
                    if key not in license_value
                }
                if reviewed_missing:
                    raise ValueError(
                        f"reviewed source license is missing fields: {sorted(reviewed_missing)}"
                    )
            if license_value["status"] in {"unknown", "restricted"}:
                warnings.append(
                    f"source {source['id']} has license status {license_value['status']}"
                )
    licenses_path = document.get("source", {}).get("licenses_path")
    if licenses_path and licenses_path not in content_files:
        raise ValueError(f"licenses file missing: {licenses_path}")
    return warnings


def validate_package_files(
    files: dict[str, bytes],
    schema: dict[str, Any],
    *,
    require_lock: bool,
) -> dict[str, Any]:
    if "course.yaml" not in files:
        raise ValueError("course.yaml is required")
    try:
        document = yaml.safe_load(files["course.yaml"].decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ValueError("course.yaml is unreadable or invalid") from exc
    if not isinstance(document, dict):
        raise ValueError("course.yaml must contain an object")
    errors = sorted(
        Draft202012Validator(schema).iter_errors(document),
        key=lambda error: list(error.path),
    )
    if errors:
        raise ValueError("; ".join(error.message for error in errors))
    content_files = {path: content for path, content in files.items() if path != "package.lock"}
    warnings = _validate_package_semantics(document, content_files)
    for key in ("objectives_path", "prerequisites_path", "units_path"):
        path = document.get("content", {}).get(key)
        if path and path not in content_files:
            raise ValueError(f"content path missing: {path}")
    content_hash = package_content_hash(content_files)
    lock_document: dict[str, Any] | None = None
    if "package.lock" not in files:
        warnings.append("package.lock missing; draft validation only")
        if require_lock:
            raise ValueError("strict validation requires package.lock")
    elif require_lock:
        try:
            lock_document = json.loads(files["package.lock"].decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("package.lock is unreadable or invalid") from exc
        if not isinstance(lock_document, dict):
            raise ValueError("package.lock must contain an object")
        if lock_document.get("schema_version") != document["schema_version"]:
            raise ValueError("package.lock schema_version does not match course.yaml")
        if lock_document.get("package") != document["package"]:
            raise ValueError("package.lock package identity does not match course.yaml")
        if lock_document.get("content_hash") != content_hash:
            raise ValueError("package.lock content_hash does not match current files")
        if lock_document.get("files") != package_file_records(content_files):
            raise ValueError("package.lock file manifest does not match current files")
        if lock_document.get("lock_hash") != package_lock_hash(lock_document):
            raise ValueError("package.lock lock_hash is invalid")
    return {
        "document": document,
        "lock": lock_document,
        "package_id": document["package"]["id"],
        "package_version": document["package"]["version"],
        "content_hash": content_hash,
        "file_count": len(content_files),
        "warnings": warnings,
    }


def read_package_archive(
    path: Path,
    *,
    max_expanded_bytes: int = 256 * 1024 * 1024,
) -> dict[str, bytes]:
    if not path.is_file() or path.stat().st_size > 2 * 1024 * 1024 * 1024:
        raise ValueError("course package archive is unavailable or too large")
    inspect_zip(str(path))
    files: dict[str, bytes] = {}
    try:
        with ZipFile(path) as archive:
            if sum(info.file_size for info in archive.infolist()) > max_expanded_bytes:
                raise ValueError("course package exceeds the in-memory import limit")
            for info in archive.infolist():
                if info.is_dir():
                    continue
                files[info.filename] = archive.read(info)
    except (OSError, BadZipFile) as exc:
        raise ValueError("invalid zip archive") from exc
    return files


class CoursePackageImportService:
    """由教学核心协调的最小课程包导入与 Validated 登记。"""

    def __init__(self, engine: Engine, data_dir: Path, schema_path: Path):
        self.engine = engine
        self.data_dir = data_dir
        self.schema_path = schema_path
        self._reconcile_published_courses()

    def _reconcile_published_courses(self) -> None:
        with self.engine.connect() as connection:
            rows = connection.execute(
                text(
                    """
                    SELECT * FROM course_packages
                    WHERE lifecycle_status IN ('Executable', 'Active')
                    ORDER BY created_at, id
                    """
                )
            ).all()
        for row_value in rows:
            row = dict(row_value._mapping)
            files = self._stored_files(row)
            validation = validate_package_files(files, self._schema(), require_lock=True)
            if validation["content_hash"] != row["content_hash"]:
                raise ValueError("stored executable course package content changed")
            with self.engine.begin() as connection:
                self._publish_course(connection, row["id"], validation, files)

    def _schema(self) -> dict[str, Any]:
        try:
            value = json.loads(self.schema_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("course package schema is unavailable") from exc
        if not isinstance(value, dict):
            raise ValueError("course package schema is invalid")
        return value

    def import_archive(self, source_path: Path) -> dict[str, Any]:
        result = validate_package_files(
            read_package_archive(source_path),
            self._schema(),
            require_lock=True,
        )
        lock_document = result["lock"]
        assert isinstance(lock_document, dict)
        package_key = result["package_id"]
        package_version = result["package_version"]
        with self.engine.connect() as connection:
            existing = connection.execute(
                text(
                    """
                    SELECT * FROM course_packages
                    WHERE package_key = :package_key AND package_version = :package_version
                    ORDER BY created_at DESC
                    """
                ),
                {"package_key": package_key, "package_version": package_version},
            ).first()
        if existing:
            value = dict(existing._mapping)
            if value["content_hash"] != result["content_hash"]:
                raise ValueError("the same package version already exists with different content")
            return self._public_record(value)

        record_id = str(uuid.uuid4())
        relative_archive = Path("course-packages") / record_id / "package.academy-course"
        target_archive = self.data_dir / relative_archive
        target_archive.parent.mkdir(parents=True, exist_ok=False)
        staging_path = target_archive.with_suffix(".importing")
        try:
            with source_path.open("rb") as source, staging_path.open("xb") as target:
                shutil.copyfileobj(source, target)
                target.flush()
                os.fsync(target.fileno())
            os.replace(staging_path, target_archive)
            validation_report = {
                "title": result["document"]["package"]["title"],
                "description": result["document"]["package"].get("description", ""),
                "schema_version": result["document"]["schema_version"],
                "file_count": result["file_count"],
                "warnings": result["warnings"],
                "grader_version": lock_document.get("grader_version"),
                "environment_digests": lock_document.get("environment_digests", []),
                "archive_path": relative_archive.as_posix(),
            }
            created_at = datetime.now(timezone.utc)
            with self.engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO course_packages
                        (id, package_key, package_version, lifecycle_status, content_hash,
                         lock_hash, validation_report_json, created_at)
                        VALUES
                        (:id, :package_key, :package_version, 'Validated', :content_hash,
                         :lock_hash, :validation_report_json, :created_at)
                        """
                    ),
                    {
                        "id": record_id,
                        "package_key": package_key,
                        "package_version": package_version,
                        "content_hash": result["content_hash"],
                        "lock_hash": lock_document["lock_hash"],
                        "validation_report_json": json.dumps(
                            validation_report,
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                        "created_at": created_at,
                    },
                )
        except Exception:
            if staging_path.exists():
                staging_path.unlink()
            if target_archive.exists():
                target_archive.unlink()
            if target_archive.parent.exists():
                target_archive.parent.rmdir()
            raise
        return self.get(record_id)

    def _public_record(self, row: dict[str, Any]) -> dict[str, Any]:
        report = json.loads(row["validation_report_json"])
        created_at = row["created_at"]
        if isinstance(created_at, datetime):
            normalized = created_at if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
            created_at = normalized.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        value = {
            "id": row["id"],
            "package_key": row["package_key"],
            "package_version": row["package_version"],
            "title": report["title"],
            "description": report["description"],
            "lifecycle_status": row["lifecycle_status"],
            "content_hash": row["content_hash"],
            "lock_hash": row["lock_hash"],
            "file_count": report["file_count"],
            "warnings": report["warnings"],
            "created_at": created_at,
        }
        if row.get("trust_record_json"):
            value["trust_record"] = json.loads(row["trust_record_json"])
        if row.get("execution_audit_json"):
            value["execution_audit"] = json.loads(row["execution_audit_json"])
        return value

    def _row(self, record_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(
                text("SELECT * FROM course_packages WHERE id = :id"),
                {"id": record_id},
            ).first()
        if not row:
            raise KeyError(record_id)
        return dict(row._mapping)

    def _stored_files(self, row: dict[str, Any]) -> dict[str, bytes]:
        report = json.loads(row["validation_report_json"])
        relative_archive = Path(report["archive_path"])
        if relative_archive.is_absolute() or ".." in relative_archive.parts:
            raise ValueError("stored course package path is invalid")
        archive_path = (self.data_dir / relative_archive).resolve()
        package_root = (self.data_dir / "course-packages").resolve()
        if package_root not in archive_path.parents:
            raise ValueError("stored course package escaped its managed directory")
        return read_package_archive(archive_path)

    def trust(
        self,
        record_id: str,
        confirmations: dict[str, bool],
        *,
        reason: str | None = None,
    ) -> dict[str, Any]:
        required = {
            "source_reviewed",
            "licenses_reviewed",
            "dockerfile_reviewed",
            "remote_inputs_reviewed",
        }
        if set(confirmations) != required or not all(confirmations.values()):
            raise ValueError("all trust confirmations must be explicitly accepted")
        row = self._row(record_id)
        if row["lifecycle_status"] != PackageLifecycle.VALIDATED:
            raise ValueError("only a Validated package can be trusted")
        trust_record = {
            "confirmed_by": "local-project-owner",
            "confirmations": confirmations,
            "reason": reason or "",
            "content_hash": row["content_hash"],
            "lock_hash": row["lock_hash"],
            "trusted_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        with self.engine.begin() as connection:
            result = connection.execute(
                text(
                    """
                    UPDATE course_packages
                    SET lifecycle_status = 'Trusted', trust_record_json = :record, updated_at = :now
                    WHERE id = :id AND lifecycle_status = 'Validated'
                    """
                ),
                {
                    "id": record_id,
                    "record": json.dumps(trust_record, ensure_ascii=False, sort_keys=True),
                    "now": datetime.now(timezone.utc),
                },
            )
            if result.rowcount != 1:
                raise ValueError("course package lifecycle changed")
        return self.get(record_id)

    def _execution_audit(
        self,
        files: dict[str, bytes],
        validation: dict[str, Any],
    ) -> dict[str, Any]:
        if validation["warnings"]:
            raise ValueError("packages with validation warnings cannot become Executable")
        documents: list[tuple[str, dict[str, Any]]] = []
        for path, content in files.items():
            if not path.endswith((".yaml", ".yml")):
                continue
            parsed = yaml.safe_load(content.decode("utf-8"))
            if isinstance(parsed, dict):
                documents.append((path, parsed))

        environments: dict[str, dict[str, Any]] = {}
        environment_digests: set[str] = set()
        capability_ids: set[str] = set()
        for path, document in documents:
            for environment in document.get("environments", []):
                if environment.get("runner") != "docker":
                    raise ValueError(f"unsupported environment runner: {path}")
                environment_id = environment["id"]
                base_images = environment.get("image", {}).get("base_images", [])
                if not base_images:
                    raise ValueError(f"environment has no locked base image: {environment_id}")
                for image in base_images:
                    image_ref = image.get("ref", "")
                    if "@sha256:" not in image_ref:
                        raise ValueError(f"environment image is not digest-pinned: {environment_id}")
                    environment_digests.add(image_ref)
                build = environment.get("build", {})
                if build.get("network") != "none":
                    raise ValueError(f"environment build network is not disabled: {environment_id}")
                for remote in build.get("remote_inputs", []):
                    if (
                        not isinstance(remote, dict)
                        or not str(remote.get("url", "")).startswith("https://")
                        or not re.fullmatch(r"[0-9a-f]{64}", str(remote.get("sha256", "")))
                    ):
                        raise ValueError(f"remote build input is not pinned: {environment_id}")
                runtime = environment.get("runtime", {})
                user_id = str(runtime.get("user", "")).split(":", 1)[0].lower()
                if (
                    runtime.get("network") is not False
                    or runtime.get("readonly_rootfs") is not True
                    or user_id in {"", "0", "root"}
                ):
                    raise ValueError(f"environment runtime policy is unsafe: {environment_id}")
                dockerfile_path = environment.get("image", {}).get("dockerfile_path")
                if dockerfile_path not in files:
                    raise ValueError(f"environment Dockerfile is missing: {environment_id}")
                dockerfile = files[dockerfile_path].decode("utf-8")
                lowered = dockerfile.casefold()
                if (
                    "--network=host" in lowered
                    or "security.insecure" in lowered
                    or re.search(r"(?m)^\s*add\s+https?://", lowered)
                ):
                    raise ValueError(f"environment Dockerfile requests unsafe build access: {environment_id}")
                environments[environment_id] = environment

            for visualization in document.get("visualizations", []):
                capability_id = visualization.get("capability_id")
                if capability_id not in REGISTERED_CAPABILITIES:
                    raise ValueError(f"unregistered visualization capability: {capability_id}")
                capability_ids.add(capability_id)

        if not environments:
            raise ValueError("no executable environment was declared")
        for path, document in documents:
            for lesson in document.get("lessons", []):
                stages = lesson.get("stages", [])
                stage_keys = [
                    stage.get("key")
                    for stage in stages
                    if isinstance(stage, dict)
                ]
                if (
                    not stage_keys
                    or stage_keys[0] != "retrieval"
                    or stage_keys[-1] != "reflection"
                    or any(
                        stage.get("lab_ref")
                        or (
                            stage.get("key") == "reflection"
                            and stage.get("assessment_group_ref")
                        )
                        for stage in stages
                        if isinstance(stage, dict)
                    )
                ):
                    raise ValueError(
                        f"lesson uses a stage capability not yet executable: {path}"
                    )
            for lab in document.get("labs", []):
                environment_ref = lab.get("runner", {}).get("environment_ref", "")
                match = COURSE_REF_PATTERN.fullmatch(environment_ref)
                if not match or match.group(1) != "environment":
                    raise ValueError(f"lab environment reference is invalid: {path}")
                environment = environments.get(match.group(2))
                if not environment:
                    raise ValueError(f"lab environment is unavailable: {path}")
                command = lab.get("runner", {}).get("command", {})
                if command.get("executable") not in environment.get("executables", []):
                    raise ValueError(f"lab executable is outside the environment allowlist: {path}")
                if not all(isinstance(item, str) and "\0" not in item for item in command.get("args", [])):
                    raise ValueError(f"lab command arguments are invalid: {path}")

        lock_document = validation["lock"]
        if sorted(environment_digests) != sorted(lock_document.get("environment_digests", [])):
            raise ValueError("environment digest audit does not match package.lock")
        return {
            "policy_version": EXECUTION_POLICY_VERSION,
            "environment_digests": sorted(environment_digests),
            "capability_ids": sorted(capability_ids),
            "build_network": "none",
            "runtime_network": "none",
            "command_mode": "argv_without_shell",
            "audited_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }

    @staticmethod
    def _title(value: Any, fallback: str) -> str:
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, dict):
            for key in ("zh-CN", "en"):
                item = value.get(key)
                if isinstance(item, str) and item.strip():
                    return item.strip()
        return fallback

    def _publish_course(
        self,
        connection: Any,
        record_id: str,
        validation: dict[str, Any],
        files: dict[str, bytes],
    ) -> None:
        package = validation["document"]["package"]
        entities = _package_entities(files)
        content_hash = validation["content_hash"]
        created_at = datetime.now(timezone.utc)
        connection.execute(
            text(
                """
                INSERT OR IGNORE INTO courses (id, title, summary, source_kind, created_at)
                VALUES (:id, :title, :summary, 'course_package', :created_at)
                """
            ),
            {
                "id": record_id,
                "title": package["title"],
                "summary": package.get("description", ""),
                "created_at": created_at,
            },
        )

        for (entity_type, entity_key), item in entities.items():
            if entity_type != "resource":
                continue
            resource_id = _definition_id(record_id, entity_type, entity_key)
            content_text: str | None = None
            resource_path = item.get("path")
            if isinstance(resource_path, str):
                if resource_path not in files:
                    raise ValueError(f"course resource is missing: {resource_path}")
                if len(files[resource_path]) > 1024 * 1024:
                    raise ValueError(f"course resource is too large: {resource_path}")
                content_text = files[resource_path].decode("utf-8")
            connection.execute(
                text(
                    """
                    INSERT INTO course_resources
                    (id, course_id, resource_key, resource_type, title, content_text,
                     external_url, definition_hash)
                    VALUES
                    (:id, :course_id, :resource_key, :resource_type, :title, :content_text,
                     :external_url, :definition_hash)
                    ON CONFLICT(id) DO UPDATE SET
                      title = excluded.title,
                      content_text = excluded.content_text,
                      external_url = excluded.external_url,
                      definition_hash = excluded.definition_hash
                    """
                ),
                {
                    "id": resource_id,
                    "course_id": record_id,
                    "resource_key": entity_key,
                    "resource_type": str(item.get("type", "markdown")),
                    "title": self._title(item.get("title"), entity_key),
                    "content_text": content_text,
                    "external_url": item.get("url"),
                    "definition_hash": _definition_hash(item),
                },
            )

        for (entity_type, entity_key), item in entities.items():
            if entity_type != "assessment-item":
                continue
            item_id = _definition_id(record_id, entity_type, entity_key)
            connection.execute(
                text(
                    """
                    INSERT INTO course_assessment_items
                    (id, course_id, item_key, item_type, prompt, definition_json, definition_hash)
                    VALUES
                    (:id, :course_id, :item_key, :item_type, :prompt, :definition_json,
                     :definition_hash)
                    ON CONFLICT(id) DO UPDATE SET
                      item_type = excluded.item_type,
                      prompt = excluded.prompt,
                      definition_json = excluded.definition_json,
                      definition_hash = excluded.definition_hash
                    """
                ),
                {
                    "id": item_id,
                    "course_id": record_id,
                    "item_key": entity_key,
                    "item_type": str(item.get("type", "structured_text")),
                    "prompt": str(item.get("prompt", "")),
                    "definition_json": json.dumps(
                        item,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                    "definition_hash": _definition_hash(item),
                },
            )

        for (entity_type, entity_key), item in entities.items():
            if entity_type != "assessment-group":
                continue
            group_id = _definition_id(record_id, entity_type, entity_key)
            connection.execute(
                text(
                    """
                    INSERT INTO course_assessment_groups
                    (id, course_id, group_key, title, required, definition_hash)
                    VALUES (:id, :course_id, :group_key, :title, :required, :definition_hash)
                    ON CONFLICT(id) DO UPDATE SET
                      title = excluded.title,
                      required = excluded.required,
                      definition_hash = excluded.definition_hash
                    """
                ),
                {
                    "id": group_id,
                    "course_id": record_id,
                    "group_key": entity_key,
                    "title": self._title(item.get("title"), entity_key),
                    "required": bool(item.get("required", False)),
                    "definition_hash": _definition_hash(item),
                },
            )
            for index, item_ref in enumerate(item.get("item_refs", [])):
                item_key = _course_ref_parts(item_ref, "assessment-item")
                connection.execute(
                    text(
                        """
                        INSERT INTO course_assessment_group_items
                        (group_id, item_id, sort_order)
                        VALUES (:group_id, :item_id, :sort_order)
                        ON CONFLICT(group_id, item_id) DO UPDATE SET
                          sort_order = excluded.sort_order
                        """
                    ),
                    {
                        "group_id": group_id,
                        "item_id": _definition_id(record_id, "assessment-item", item_key),
                        "sort_order": index,
                    },
                )

        for (entity_type, entity_key), item in entities.items():
            if entity_type != "lab":
                continue
            lab_id = _definition_id(record_id, entity_type, entity_key)
            workspace = item.get("workspace", {})
            starter_dir = workspace.get("starter_dir")
            if not isinstance(starter_dir, str):
                raise ValueError(f"course lab starter directory is missing: {entity_key}")
            starter_files = _expand_package_globs(files, starter_dir, ["**", "*"])
            snapshot_patterns = workspace.get("snapshot", {}).get("include", [])
            editable_patterns = workspace.get("editable", [])
            if not starter_files or not isinstance(snapshot_patterns, list):
                raise ValueError(f"course lab starter or snapshot set is empty: {entity_key}")
            snapshot_files = _expand_package_globs(files, starter_dir, snapshot_patterns)
            editable_files = _expand_package_globs(files, starter_dir, editable_patterns)
            visible_tests_path = item.get("grading", {}).get("visible_tests_path")
            if not isinstance(visible_tests_path, str):
                raise ValueError(f"course lab visible tests are missing: {entity_key}")
            visible_test_files = _expand_package_globs(files, visible_tests_path, ["**", "*"])
            if not visible_test_files:
                raise ValueError(f"course lab visible tests are empty: {entity_key}")
            environment_ref = item.get("runner", {}).get("environment_ref")
            environment_key = _course_ref_parts(environment_ref, "environment")
            environment = entities[("environment", environment_key)]
            base_images = environment.get("image", {}).get("base_images", [])
            if not base_images or not isinstance(base_images[0].get("ref"), str):
                raise ValueError(f"course lab image digest is missing: {entity_key}")
            lab_definition = {
                "package_content_hash": content_hash,
                "starter_dir": starter_dir,
                "starter_files": starter_files,
                "editable_files": editable_files,
                "snapshot_files": snapshot_files,
                "visible_tests_path": visible_tests_path,
                "visible_test_files": visible_test_files,
                "command": item.get("runner", {}).get("command", {}),
                "limits": item.get("limits", {}),
                "runner_image_digest": base_images[0]["ref"],
            }
            connection.execute(
                text(
                    """
                    INSERT INTO lab_definitions
                    (id, course_id, title, summary, runner_type, created_at, source_kind,
                     definition_json, definition_hash, learning_task_id)
                    VALUES
                    (:id, :course_id, :title, :summary, 'python_project', :created_at,
                     'course_package', :definition_json, :definition_hash, NULL)
                    ON CONFLICT(id) DO UPDATE SET
                      title = excluded.title,
                      summary = excluded.summary,
                      definition_json = excluded.definition_json,
                      definition_hash = excluded.definition_hash
                    """
                ),
                {
                    "id": lab_id,
                    "course_id": record_id,
                    "title": self._title(item.get("title"), entity_key),
                    "summary": str(
                        item.get(
                            "summary",
                            "课程包固定实验；使用不可变快照和受限 Runner 形成确定性证据。",
                        )
                    ),
                    "created_at": created_at,
                    "definition_json": json.dumps(
                        lab_definition,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                    "definition_hash": _definition_hash(item),
                },
            )

        for (entity_type, entity_key), item in entities.items():
            if entity_type != "lesson":
                continue
            lesson_id = _definition_id(record_id, entity_type, entity_key)
            stages: list[dict[str, Any]] = []
            for stage in item.get("stages", []):
                stage_value = {
                    "key": stage["key"],
                    "estimated_minutes": int(stage.get("estimated_minutes", 5)),
                    "resource_ids": [
                        _definition_id(
                            record_id,
                            "resource",
                            _course_ref_parts(resource_ref, "resource"),
                        )
                        for resource_ref in stage.get("resource_refs", [])
                    ],
                    "assessment_group_id": (
                        _definition_id(
                            record_id,
                            "assessment-group",
                            _course_ref_parts(
                                stage["assessment_group_ref"],
                                "assessment-group",
                            ),
                        )
                        if stage.get("assessment_group_ref")
                        else None
                    ),
                    "lab_definition_id": (
                        _definition_id(
                            record_id,
                            "lab",
                            _course_ref_parts(stage["lab_ref"], "lab"),
                        )
                        if stage.get("lab_ref")
                        else None
                    ),
                }
                stages.append(stage_value)
            if not stages:
                raise ValueError(f"course lesson has no stages: {entity_key}")
            delayed_review = item.get("delayed_review")
            connection.execute(
                text(
                    """
                    INSERT INTO course_lessons
                    (id, course_id, lesson_key, title, estimated_minutes, stages_json,
                     delayed_review_json, definition_hash)
                    VALUES
                    (:id, :course_id, :lesson_key, :title, :estimated_minutes, :stages_json,
                     :delayed_review_json, :definition_hash)
                    ON CONFLICT(id) DO UPDATE SET
                      title = excluded.title,
                      estimated_minutes = excluded.estimated_minutes,
                      stages_json = excluded.stages_json,
                      delayed_review_json = excluded.delayed_review_json,
                      definition_hash = excluded.definition_hash
                    """
                ),
                {
                    "id": lesson_id,
                    "course_id": record_id,
                    "lesson_key": entity_key,
                    "title": self._title(item.get("title"), entity_key),
                    "estimated_minutes": int(item.get("estimated_minutes", 20)),
                    "stages_json": json.dumps(
                        stages,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                    "delayed_review_json": (
                        json.dumps(
                            delayed_review,
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        )
                        if isinstance(delayed_review, dict)
                        else None
                    ),
                    "definition_hash": _definition_hash(item),
                },
            )

        ordered_refs: list[tuple[str, str]] = []
        units = sorted(
            (
                item
                for (entity_type, _), item in entities.items()
                if entity_type == "unit"
            ),
            key=lambda value: (int(value.get("sequence", 0)), str(value["id"])),
        )
        for unit in units:
            ordered_refs.extend(
                ("lesson", _course_ref_parts(reference, "lesson"))
                for reference in unit.get("lesson_refs", [])
            )
            ordered_refs.extend(
                ("lab", _course_ref_parts(reference, "lab"))
                for reference in unit.get("lab_refs", [])
            )
        if not ordered_refs:
            ordered_refs = sorted(
                (entity_type, entity_key)
                for entity_type, entity_key in entities
                if entity_type in {"lesson", "lab"}
            )

        seen: set[tuple[str, str]] = set()
        sort_order = 100
        for task_kind, entity_key in ordered_refs:
            if (task_kind, entity_key) in seen:
                continue
            seen.add((task_kind, entity_key))
            item = entities[(task_kind, entity_key)]
            definition_id = _definition_id(record_id, task_kind, entity_key)
            # 沿用 0005 纵向切片已发布的任务 ID 算法，升级后不会产生重复任务。
            task_id = definition_id
            connection.execute(
                text(
                    """
                    INSERT INTO learning_tasks
                    (id, course_id, kind, title, reason, estimated_minutes, status, sort_order,
                     target_definition_id, definition_hash)
                    VALUES
                    (:id, :course_id, :kind, :title, :reason, :minutes, 'pending', :sort_order,
                     :target_definition_id, :definition_hash)
                    ON CONFLICT(id) DO UPDATE SET
                      title = excluded.title,
                      reason = excluded.reason,
                      estimated_minutes = excluded.estimated_minutes,
                      sort_order = excluded.sort_order,
                      target_definition_id = excluded.target_definition_id,
                      definition_hash = excluded.definition_hash
                    """
                ),
                {
                    "id": task_id,
                    "course_id": record_id,
                    "kind": task_kind,
                    "title": self._title(item.get("title"), entity_key),
                    "reason": (
                        "依次完成提取、导读、练习与复盘；仅有可验证证据才推进。"
                        if task_kind == "lesson"
                        else "使用课程包 starter、不可变快照和受限测试形成实验正确性证据。"
                    ),
                    "minutes": int(item.get("estimated_minutes", 20)),
                    "sort_order": sort_order,
                    "target_definition_id": definition_id,
                    "definition_hash": _definition_hash(item),
                },
            )
            if task_kind == "lab":
                connection.execute(
                    text(
                        """
                        UPDATE lab_definitions SET learning_task_id = :task_id
                        WHERE id = :definition_id
                        """
                    ),
                    {"task_id": task_id, "definition_id": definition_id},
                )
            sort_order += 10

    def authorize_execution(self, record_id: str) -> dict[str, Any]:
        row = self._row(record_id)
        if row["lifecycle_status"] != PackageLifecycle.TRUSTED:
            raise ValueError("only a Trusted package can be authorized for execution")
        files = self._stored_files(row)
        validation = validate_package_files(files, self._schema(), require_lock=True)
        if validation["content_hash"] != row["content_hash"]:
            raise ValueError("stored course package content changed")
        audit = self._execution_audit(files, validation)
        with self.engine.begin() as connection:
            result = connection.execute(
                text(
                    """
                    UPDATE course_packages
                    SET lifecycle_status = 'Executable', execution_audit_json = :audit, updated_at = :now
                    WHERE id = :id AND lifecycle_status = 'Trusted'
                    """
                ),
                {
                    "id": record_id,
                    "audit": json.dumps(audit, ensure_ascii=False, sort_keys=True),
                    "now": datetime.now(timezone.utc),
                },
            )
            if result.rowcount != 1:
                raise ValueError("course package lifecycle changed")
            self._publish_course(connection, record_id, validation, files)
        return self.get(record_id)

    def revoke_trust(self, record_id: str, reason: str) -> dict[str, Any]:
        if not reason.strip():
            raise ValueError("a revocation reason is required")
        row = self._row(record_id)
        if row["lifecycle_status"] not in {
            PackageLifecycle.TRUSTED,
            PackageLifecycle.EXECUTABLE,
        }:
            raise ValueError("course package trust cannot be revoked in its current state")
        revocation = {
            "revoked_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "reason": reason.strip(),
            "previous_status": row["lifecycle_status"],
        }
        trust_record = json.loads(row["trust_record_json"] or "{}")
        trust_record["revocation"] = revocation
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    """
                    UPDATE course_packages
                    SET lifecycle_status = 'Rejected', trust_record_json = :record, updated_at = :now
                    WHERE id = :id
                    """
                ),
                {
                    "id": record_id,
                    "record": json.dumps(trust_record, ensure_ascii=False, sort_keys=True),
                    "now": datetime.now(timezone.utc),
                },
            )
        return self.get(record_id)

    def get(self, record_id: str) -> dict[str, Any]:
        return self._public_record(self._row(record_id))

    def list_records(self) -> list[dict[str, Any]]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                text("SELECT * FROM course_packages ORDER BY created_at DESC, id")
            ).all()
        return [self._public_record(dict(row._mapping)) for row in rows]


def inspect_zip(path: str, *, max_bytes: int = 2 * 1024 * 1024 * 1024) -> tuple[str, ...]:
    try:
        archive = ZipFile(path)
    except (OSError, BadZipFile) as exc:
        raise ValueError("invalid zip archive") from exc
    names: list[str] = []
    collision_keys: set[str] = set()
    total_uncompressed = 0
    with archive:
        if len(archive.infolist()) > 50_000:
            raise ValueError("too many archive entries")
        for info in archive.infolist():
            validate_relative_path(info.filename.rstrip("/"))
            if _is_symlink(info):
                raise ValueError("symlinks and reparse points are forbidden")
            if info.file_size > max_bytes:
                raise ValueError("archive member exceeds size limit")
            total_uncompressed += info.file_size
            if total_uncompressed > 8 * 1024 * 1024 * 1024:
                raise ValueError("expanded archive exceeds size limit")
            if info.compress_size and info.file_size / info.compress_size > 100:
                raise ValueError("compression ratio exceeds limit")
            key = _normalized_collision_key(info.filename)
            if key in collision_keys:
                raise ValueError("Unicode/casefold path collision")
            collision_keys.add(key)
            names.append(info.filename)
    return tuple(names)


class CoursePackageGate:
    def __init__(self) -> None:
        self._packages: dict[str, PackageValidation] = {}

    def import_package(self, files: dict[str, bytes]) -> PackageValidation:
        package_id = str(uuid.uuid4())
        record = PackageValidation(
            package_id=package_id,
            lifecycle=PackageLifecycle.IMPORTED,
            content_hash=package_content_hash(files),
            files=tuple(sorted(files)),
        )
        self._packages[package_id] = record
        return record

    def transition(self, package_id: str, target: PackageLifecycle) -> PackageValidation:
        current = self._packages[package_id]
        allowed = {
            PackageLifecycle.IMPORTED: {PackageLifecycle.VALIDATED, PackageLifecycle.REJECTED},
            PackageLifecycle.VALIDATED: {PackageLifecycle.TRUSTED, PackageLifecycle.REJECTED},
            PackageLifecycle.TRUSTED: {PackageLifecycle.EXECUTABLE, PackageLifecycle.REJECTED},
            PackageLifecycle.EXECUTABLE: {PackageLifecycle.ACTIVE, PackageLifecycle.REJECTED},
            PackageLifecycle.ACTIVE: set(),
            PackageLifecycle.REJECTED: set(),
        }
        if target not in allowed[current.lifecycle]:
            raise ValueError(f"invalid lifecycle transition {current.lifecycle} -> {target}")
        updated = PackageValidation(current.package_id, target, current.content_hash, current.files, current.warnings)
        self._packages[package_id] = updated
        return updated

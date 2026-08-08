from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, text


BACKUP_SCHEMA_VERSION = 1
INCLUDED_ROOTS = ("snapshots", "transfer-staging", "user-documents")


class BackupRejected(ValueError):
    pass


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_relative(path: Path) -> str:
    value = path.as_posix()
    if path.is_absolute() or ".." in path.parts or value.startswith("/"):
        raise BackupRejected("备份包含不安全的相对路径。")
    return value


class BackupService:
    """创建完整标记的核心备份，并在隔离目录验证后给出恢复报告。"""

    def __init__(self, engine: Engine, data_dir: Path, *, app_version: str):
        self.engine = engine
        self.data_dir = data_dir.resolve()
        self.backups_dir = self.data_dir / "backups"
        self.validation_dir = self.data_dir / "restore-validation"
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        self.validation_dir.mkdir(parents=True, exist_ok=True)
        self.app_version = app_version

    def create(self) -> dict[str, Any]:
        backup_id = str(uuid.uuid4())
        staging = self.backups_dir / f".{backup_id}.staging"
        final = self.backups_dir / backup_id
        staging.mkdir(parents=False, exist_ok=False)
        try:
            database_target = staging / "academy.db"
            source_database = self.data_dir / "academy.db"
            with closing(sqlite3.connect(source_database)) as source, closing(
                sqlite3.connect(database_target)
            ) as destination:
                source.backup(destination)

            for name in ("m0-runtime.json",):
                source = self.data_dir / name
                if source.is_file():
                    shutil.copyfile(source, staging / name)
            for root_name in INCLUDED_ROOTS:
                source_root = self.data_dir / root_name
                if source_root.is_dir():
                    self._copy_tree_without_links(source_root, staging / root_name)

            files = self._file_manifest(staging)
            with self.engine.connect() as connection:
                schema_version = str(
                    connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                )
                profile = connection.execute(
                    text("SELECT timezone FROM user_profile WHERE id = 1")
                ).first()
            manifest = {
                "backup_schema_version": BACKUP_SCHEMA_VERSION,
                "backup_id": backup_id,
                "app_version": self.app_version,
                "database_schema_version": schema_version,
                "created_at": _utc_now(),
                "timezone": profile.timezone if profile else "Asia/Shanghai",
                "complete": True,
                "files": files,
                "exclusions": [
                    {
                        "category": "external_not_backed_up",
                        "path": "workspaces",
                        "reason": "可编辑工作区不是默认核心备份；不可变评分 snapshot 已包含。",
                    },
                    {
                        "category": "external_not_backed_up",
                        "path": "course-packages",
                        "reason": "可重新导入课程包未进入当前内置课程纵向切片。",
                    },
                ],
            }
            manifest_bytes = json.dumps(
                manifest,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            ).encode("utf-8")
            temporary_manifest = staging / ".backup_manifest.json.tmp"
            temporary_manifest.write_bytes(manifest_bytes)
            os.replace(temporary_manifest, staging / "backup_manifest.json")
            self._validate_directory(staging, expected_backup_id=backup_id)
            os.replace(staging, final)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return self.public_backup(final)

    def list(self) -> list[dict[str, Any]]:
        values = []
        for candidate in self.backups_dir.iterdir():
            if not candidate.is_dir() or candidate.name.startswith("."):
                continue
            try:
                values.append(self.public_backup(candidate))
            except BackupRejected:
                continue
        return sorted(values, key=lambda item: item["created_at"], reverse=True)

    def public_backup(self, backup_dir: Path) -> dict[str, Any]:
        manifest = self._read_manifest(backup_dir)
        return {
            "id": manifest["backup_id"],
            "created_at": manifest["created_at"],
            "app_version": manifest["app_version"],
            "database_schema_version": manifest["database_schema_version"],
            "complete": manifest["complete"],
            "file_count": len(manifest["files"]),
            "total_bytes": sum(int(item["size_bytes"]) for item in manifest["files"]),
            "exclusions": manifest["exclusions"],
        }

    def validate(self, backup_id: str) -> dict[str, Any]:
        backup_dir = self._resolve_backup(backup_id)
        isolated = Path(
            tempfile.mkdtemp(
                prefix=f"{backup_id}-",
                dir=self.validation_dir,
            )
        )
        try:
            self._copy_tree_without_links(backup_dir, isolated)
            details = self._validate_directory(isolated, expected_backup_id=backup_id)
            return {
                "backup_id": backup_id,
                "status": "valid",
                "checked_at": _utc_now(),
                **details,
            }
        finally:
            shutil.rmtree(isolated, ignore_errors=True)

    def restore_to_isolated(self, backup_id: str, target_dir: Path) -> dict[str, Any]:
        """供可重复恢复演练使用；不覆盖当前运行中的数据目录。"""
        backup_dir = self._resolve_backup(backup_id)
        target = target_dir.resolve()
        if target == self.data_dir or self.data_dir in target.parents:
            raise BackupRejected("恢复演练目标不得覆盖当前数据目录。")
        if target.exists() and any(target.iterdir()):
            raise BackupRejected("恢复演练目标必须为空。")
        target.mkdir(parents=True, exist_ok=True)
        try:
            self._copy_tree_without_links(backup_dir, target)
            (target / "backup_manifest.json").unlink(missing_ok=True)
            return {
                "backup_id": backup_id,
                "status": "restored_to_isolated",
                "target_database_sha256": _sha256(target / "academy.db"),
            }
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            raise

    def _resolve_backup(self, backup_id: str) -> Path:
        try:
            parsed = str(uuid.UUID(backup_id))
        except ValueError as exc:
            raise BackupRejected("备份 ID 无效。") from exc
        candidate = (self.backups_dir / parsed).resolve()
        if candidate.parent != self.backups_dir.resolve() or not candidate.is_dir():
            raise BackupRejected("备份不存在。")
        return candidate

    @staticmethod
    def _copy_tree_without_links(source: Path, target: Path) -> None:
        source = source.resolve(strict=True)
        target.mkdir(parents=True, exist_ok=True)
        for candidate in source.rglob("*"):
            relative = candidate.relative_to(source)
            destination = target / relative
            metadata = candidate.stat(follow_symlinks=False)
            attributes = getattr(metadata, "st_file_attributes", 0)
            if candidate.is_symlink() or attributes & 0x400:
                raise BackupRejected("备份源包含链接或重解析点。")
            if candidate.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
            elif candidate.is_file():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(candidate, destination)
            else:
                raise BackupRejected("备份源包含不支持的文件类型。")

    @staticmethod
    def _file_manifest(root: Path) -> list[dict[str, Any]]:
        records = []
        for candidate in sorted(path for path in root.rglob("*") if path.is_file()):
            relative = candidate.relative_to(root)
            if relative.name.startswith("."):
                continue
            category = (
                "database"
                if relative.as_posix() == "academy.db"
                else "runtime_audit"
                if relative.as_posix() == "m0-runtime.json"
                else "code_snapshot"
                if relative.parts[0] == "snapshots"
                else "user_document"
                if relative.parts[0] == "user-documents"
                else "transfer_snapshot"
            )
            records.append(
                {
                    "category": category,
                    "relative_path": _safe_relative(relative),
                    "size_bytes": candidate.stat().st_size,
                    "sha256": _sha256(candidate),
                }
            )
        return records

    @staticmethod
    def _read_manifest(backup_dir: Path) -> dict[str, Any]:
        try:
            raw = (backup_dir / "backup_manifest.json").read_bytes()
            if len(raw) > 5 * 1024 * 1024:
                raise BackupRejected("备份 manifest 超过大小限制。")
            manifest = json.loads(raw.decode("utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BackupRejected("备份 manifest 不可用。") from exc
        if (
            not isinstance(manifest, dict)
            or manifest.get("backup_schema_version") != BACKUP_SCHEMA_VERSION
            or manifest.get("complete") is not True
            or not isinstance(manifest.get("files"), list)
        ):
            raise BackupRejected("备份未完成或版本不兼容。")
        return manifest

    def _validate_directory(
        self,
        backup_dir: Path,
        *,
        expected_backup_id: str,
    ) -> dict[str, Any]:
        manifest = self._read_manifest(backup_dir)
        if manifest.get("backup_id") != expected_backup_id:
            raise BackupRejected("备份 ID 与 manifest 不一致。")
        declared_paths: set[str] = set()
        for item in manifest["files"]:
            try:
                relative = Path(str(item["relative_path"]))
                relative_text = _safe_relative(relative)
                size = int(item["size_bytes"])
                digest = str(item["sha256"])
            except (KeyError, TypeError, ValueError) as exc:
                raise BackupRejected("备份文件记录无效。") from exc
            if relative_text in declared_paths or len(digest) != 64:
                raise BackupRejected("备份文件记录重复或哈希无效。")
            declared_paths.add(relative_text)
            candidate = backup_dir / relative
            try:
                resolved = candidate.resolve(strict=True)
            except OSError as exc:
                raise BackupRejected("备份文件缺失。") from exc
            if backup_dir.resolve() not in resolved.parents or not resolved.is_file():
                raise BackupRejected("备份文件越界。")
            if resolved.stat().st_size != size or _sha256(resolved) != digest:
                raise BackupRejected("备份文件大小或哈希不一致。")
        actual_paths = {
            _safe_relative(candidate.relative_to(backup_dir))
            for candidate in backup_dir.rglob("*")
            if candidate.is_file() and candidate.name != "backup_manifest.json"
        }
        if actual_paths != declared_paths:
            raise BackupRejected("备份包含未声明文件或 manifest 遗漏。")
        if "academy.db" not in declared_paths:
            raise BackupRejected("备份缺少数据库。")

        database_path = backup_dir / "academy.db"
        uri = f"file:{database_path.as_posix()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as database:
            if database.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise BackupRejected("备份数据库完整性检查失败。")
            foreign_key_issues = database.execute("PRAGMA foreign_key_check").fetchall()
            if foreign_key_issues:
                raise BackupRejected("备份数据库存在外键问题。")
            snapshot_ids = [
                row[0]
                for row in database.execute("SELECT id FROM workspace_snapshots").fetchall()
            ]
            has_user_documents = database.execute(
                """
                SELECT 1
                FROM sqlite_master
                WHERE type = 'table' AND name = 'user_documents'
                """
            ).fetchone()
            document_records = (
                database.execute(
                    """
                    SELECT d.id, f.relative_path, f.sha256, f.size_bytes
                    FROM user_documents d
                    JOIN file_records f ON f.id = d.file_record_id
                    """
                ).fetchall()
                if has_user_documents
                else []
            )
        for snapshot_id in snapshot_ids:
            for name in ("solution.py", "manifest.json"):
                relative = f"snapshots/{snapshot_id}/{name}"
                if relative not in declared_paths:
                    raise BackupRejected("备份缺少评分所需的不可变快照文件。")
        for _document_id, relative, digest, size_bytes in document_records:
            if relative not in declared_paths:
                raise BackupRejected("备份缺少已导入的本地教材文件。")
            candidate = backup_dir / relative
            if candidate.stat().st_size != int(size_bytes) or _sha256(candidate) != digest:
                raise BackupRejected("备份中的本地教材与文件记录不一致。")
        return {
            "database_integrity": "ok",
            "foreign_key_issues": 0,
            "snapshot_reference_count": len(snapshot_ids),
            "document_reference_count": len(document_records),
            "file_count": len(declared_paths),
        }

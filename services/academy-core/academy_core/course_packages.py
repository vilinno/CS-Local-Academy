from __future__ import annotations

import hashlib
import json
import os
import posixpath
import unicodedata
import uuid
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile, ZipInfo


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

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path, PurePosixPath

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "academy-core"))
from academy_core.course_packages import package_content_hash, validate_relative_path  # noqa: E402


SCHEMA_PATH = ROOT / "packages" / "course-schema" / "schema" / "1.0" / "course.schema.json"


def _file_records(files: dict[str, bytes]) -> list[dict[str, str | int]]:
    return [
        {"path": path, "sha256": hashlib.sha256(content).hexdigest(), "size_bytes": len(content)}
        for path, content in sorted(files.items(), key=lambda item: item[0].encode("utf-8"))
    ]


def _lock_hash(lock_document: dict) -> str:
    hash_input = {key: value for key, value in lock_document.items() if key != "lock_hash"}
    canonical = json.dumps(hash_input, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _verify_lock(course_dir: Path, document: dict, files: dict[str, bytes], content_hash: str) -> None:
    lock_path = course_dir / "package.lock"
    try:
        lock_document = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("package.lock is unreadable or invalid") from exc
    if not isinstance(lock_document, dict):
        raise ValueError("package.lock must contain an object")
    if lock_document.get("schema_version") != document["schema_version"]:
        raise ValueError("package.lock schema_version does not match course.yaml")
    if lock_document.get("package") != document["package"]:
        raise ValueError("package.lock package identity does not match course.yaml")
    if lock_document.get("content_hash") != content_hash:
        raise ValueError("package.lock content_hash does not match current files")
    if lock_document.get("files") != _file_records(files):
        raise ValueError("package.lock file manifest does not match current files")
    lock_hash = lock_document.get("lock_hash")
    if not isinstance(lock_hash, str) or lock_hash != _lock_hash(lock_document):
        raise ValueError("package.lock lock_hash is invalid")


def load_course(course_dir: Path) -> tuple[dict, dict[str, bytes]]:
    course_file = course_dir / "course.yaml"
    if not course_file.is_file():
        raise ValueError("course.yaml is required")
    document = yaml.safe_load(course_file.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("course.yaml must contain an object")
    files: dict[str, bytes] = {}
    for path in course_dir.rglob("*"):
        if not path.is_file() or path.name == "package.lock":
            continue
        relative = path.relative_to(course_dir).as_posix()
        validate_relative_path(relative)
        files[relative] = path.read_bytes()
    return document, files


def validate(course_dir: Path, *, strict: bool = False) -> dict:
    document, files = load_course(course_dir)
    content_hash = package_content_hash(files)
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(document), key=lambda error: list(error.path))
    if errors:
        raise ValueError("; ".join(error.message for error in errors))
    warnings: list[str] = []
    for key in ("objectives_path", "prerequisites_path", "units_path"):
        path = document.get("content", {}).get(key)
        if path and path not in files:
            raise ValueError(f"content path missing: {path}")
    lock_path = course_dir / "package.lock"
    if not lock_path.is_file():
        warnings.append("package.lock missing; draft validation only")
        if strict:
            raise ValueError("strict validation requires package.lock")
    elif strict:
        _verify_lock(course_dir, document, files, content_hash)
    return {
        "package_id": document["package"]["id"],
        "package_version": document["package"]["version"],
        "content_hash": content_hash,
        "file_count": len(files),
        "warnings": warnings,
    }


def lock(course_dir: Path) -> dict:
    document, files = load_course(course_dir)
    result = validate(course_dir, strict=False)
    lock_body = {
        "schema_version": document["schema_version"],
        "package": document["package"],
        "content_hash": result["content_hash"],
        "files": _file_records(files),
        "protected_material_ids": [],
        "grader_version": "m0-fixture",
        "environment_digests": [],
    }
    lock_body["lock_hash"] = _lock_hash(lock_body)
    (course_dir / "package.lock").write_text(json.dumps(lock_body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return lock_body


def pack(course_dir: Path, output: Path) -> None:
    validate(course_dir, strict=True)
    if not (course_dir / "package.lock").is_file():
        raise ValueError("package.lock is required")
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(course_dir.rglob("*")):
            if path.is_file():
                relative = path.relative_to(course_dir).as_posix()
                validate_relative_path(relative)
                archive.write(path, relative)


def main() -> int:
    parser = argparse.ArgumentParser(prog="academy-course")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "inspect", "lock"):
        sub = subparsers.add_parser(name)
        sub.add_argument("directory", type=Path)
        if name == "validate":
            sub.add_argument("--strict", action="store_true")
    pack_parser = subparsers.add_parser("pack")
    pack_parser.add_argument("directory", type=Path)
    pack_parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "validate":
            result = validate(args.directory.resolve(), strict=args.strict)
        elif args.command == "inspect":
            result = validate(args.directory.resolve(), strict=False)
        elif args.command == "lock":
            result = lock(args.directory.resolve())
        else:
            pack(args.directory.resolve(), args.out.resolve())
            result = {"output": str(args.out.resolve())}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"academy course error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "academy-core"))
from academy_core.course_packages import (  # noqa: E402
    package_file_records,
    package_lock_hash,
    validate_package_files,
    validate_relative_path,
)
try:  # noqa: E402
    from .course_learning_audit import audit_learning_package
except ImportError:  # pragma: no cover - direct script execution
    from course_learning_audit import audit_learning_package


SCHEMA_PATH = ROOT / "packages" / "course-schema" / "schema" / "1.0" / "course.schema.json"
IMAGE_DIGEST_PATTERN = re.compile(r"(?:[a-z0-9./_-]+)?@sha256:[0-9a-f]{64}")


def _file_records(files: dict[str, bytes]) -> list[dict[str, str | int]]:
    return package_file_records(files)


def _lock_hash(lock_document: dict) -> str:
    return package_lock_hash(lock_document)


def _environment_digests(files: dict[str, bytes]) -> list[str]:
    digests: set[str] = set()
    for path, content in files.items():
        if not path.endswith((".yaml", ".yml", "Dockerfile")):
            continue
        text = content.decode("utf-8", errors="strict")
        digests.update(IMAGE_DIGEST_PATTERN.findall(text))
    return sorted(digests)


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
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    lock_path = course_dir / "package.lock"
    package_files = dict(files)
    if lock_path.is_file():
        package_files["package.lock"] = lock_path.read_bytes()
    validated = validate_package_files(package_files, schema, require_lock=strict)
    return {
        "package_id": document["package"]["id"],
        "package_version": document["package"]["version"],
        "content_hash": validated["content_hash"],
        "file_count": len(files),
        "warnings": validated["warnings"],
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
        "grader_version": f"content-sha256:{result['content_hash']}",
        "environment_digests": _environment_digests(files),
    }
    lock_body["lock_hash"] = _lock_hash(lock_body)
    (course_dir / "package.lock").write_text(json.dumps(lock_body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return lock_body


def learning_audit(course_dir: Path, *, required_units: list[str] | None = None) -> dict:
    document, files = load_course(course_dir)
    return audit_learning_package(document, files, required_units=required_units)


def pack(
    course_dir: Path,
    output: Path,
    *,
    learning_gate: bool = False,
    required_units: list[str] | None = None,
) -> None:
    validate(course_dir, strict=True)
    if learning_gate:
        audit = learning_audit(course_dir, required_units=required_units)
        if not audit["passed"]:
            raise ValueError("learning evidence audit failed: " + "; ".join(audit["errors"]))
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
    pack_parser.add_argument(
        "--learning-gate",
        action="store_true",
        help="要求每个要求单元具备真实学习证据链后才打包",
    )
    pack_parser.add_argument(
        "--required-unit",
        action="append",
        default=None,
        help="覆盖课程 completion.required_units；可重复指定",
    )
    audit_parser = subparsers.add_parser(
        "audit-learning",
        help="审计课程包是否具备可执行的真实学习证据链",
    )
    audit_parser.add_argument("directory", type=Path)
    audit_parser.add_argument(
        "--required-unit",
        action="append",
        default=None,
        help="覆盖课程 completion.required_units；可重复指定",
    )
    args = parser.parse_args()
    try:
        if args.command == "validate":
            result = validate(args.directory.resolve(), strict=args.strict)
        elif args.command == "inspect":
            result = validate(args.directory.resolve(), strict=False)
        elif args.command == "lock":
            result = lock(args.directory.resolve())
        elif args.command == "audit-learning":
            result = learning_audit(
                args.directory.resolve(),
                required_units=args.required_unit,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["passed"] else 2
        else:
            pack(
                args.directory.resolve(),
                args.out.resolve(),
                learning_gate=args.learning_gate,
                required_units=args.required_unit,
            )
            result = {"output": str(args.out.resolve())}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"academy course error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from scripts.course_cli import lock, pack, validate


FIXTURE = Path("packages/course-schema/fixtures/valid/minimal-exploration")


def _locked_course(tmp_path: Path) -> Path:
    course_dir = tmp_path / "course"
    shutil.copytree(FIXTURE, course_dir)
    lock(course_dir)
    return course_dir


def test_lock_supports_strict_validation_and_pack(tmp_path):
    course_dir = _locked_course(tmp_path)

    result = validate(course_dir, strict=True)
    output = tmp_path / "course.zip"
    pack(course_dir, output)

    assert result["warnings"] == []
    assert output.is_file()


@pytest.mark.parametrize("mutation", ["change", "add", "delete", "lock_hash"])
def test_strict_validation_and_pack_reject_stale_or_tampered_lock(tmp_path, mutation):
    course_dir = _locked_course(tmp_path)

    if mutation == "change":
        licenses = course_dir / "LICENSES.md"
        licenses.write_text(licenses.read_text(encoding="utf-8") + "\nchanged\n", encoding="utf-8")
    elif mutation == "add":
        (course_dir / "extra.txt").write_text("new file\n", encoding="utf-8")
    elif mutation == "delete":
        (course_dir / "LICENSES.md").unlink()
    else:
        lock_path = course_dir / "package.lock"
        lock_document = json.loads(lock_path.read_text(encoding="utf-8"))
        lock_document["lock_hash"] = "0" * 64
        lock_path.write_text(json.dumps(lock_document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="package.lock"):
        validate(course_dir, strict=True)
    with pytest.raises(ValueError, match="package.lock"):
        pack(course_dir, tmp_path / f"{mutation}.zip")

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from scripts.course_cli import lock, pack, validate


FIXTURE = Path("packages/course-schema/fixtures/valid/minimal-exploration")
CS106A_SAMPLE = Path("courses/cs106a-local-sample")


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


def test_cs106a_sample_accepts_approved_workload_contract(tmp_path):
    course_dir = tmp_path / "cs106a-sample"
    shutil.copytree(CS106A_SAMPLE, course_dir)

    draft = validate(course_dir)
    lock_document = lock(course_dir)
    strict = validate(course_dir, strict=True)

    assert draft["package_id"] == "local.cs106a.u0-sample"
    assert strict["warnings"] == []
    assert lock_document["grader_version"].startswith("content-sha256:")
    assert lock_document["environment_digests"] == [
        "docker.io/library/python@sha256:423ed6ab25b1921a477529254bfeeabf5855151dc2c3141699a1bfc852199fbf"
    ]


def test_cs106a_sample_rejects_missing_course_ref_target(tmp_path):
    course_dir = tmp_path / "cs106a-sample"
    shutil.copytree(CS106A_SAMPLE, course_dir)
    units_path = course_dir / "syllabus" / "units.yaml"
    units = yaml.safe_load(units_path.read_text(encoding="utf-8"))
    units["units"][0]["lesson_refs"] = ["course://lesson/missing-lesson"]
    units_path.write_text(
        yaml.safe_dump(units, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="CourseRef target not found"):
        validate(course_dir)


def test_cs106a_sample_lab_starter_fails_and_reference_passes(tmp_path):
    workspace = tmp_path / "workspace"
    shutil.copytree(
        CS106A_SAMPLE / "labs" / "u00-environment-check" / "starter",
        workspace,
    )
    shutil.copytree(
        CS106A_SAMPLE / "labs" / "u00-environment-check" / "tests",
        workspace / "tests",
    )

    starter = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests"],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )
    assert starter.returncode == 1
    (workspace / "diagnose.py").write_text(
        "import sys\n\n"
        "def build_environment_report():\n"
        "    return {'python_major': sys.version_info.major, 'ready': sys.version_info.major == 3}\n",
        encoding="utf-8",
    )
    reference = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests"],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )
    assert reference.returncode == 0, reference.stdout + reference.stderr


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

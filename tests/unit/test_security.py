from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from academy_core.course_packages import CoursePackageGate, PackageLifecycle, inspect_zip, validate_relative_path
from academy_core.runner import DockerPolicy, build_run_command, validate_policy
from academy_core.security.sanitize import sanitize_html, sanitize_mermaid, sanitize_notebook, sanitize_svg
from academy_core.transfers import TransferPreviewManager


def test_html_sanitizer_removes_scripts_and_event_handlers():
    result = sanitize_html('<p onclick="alert(1)">safe</p><script>steal()</script><iframe src="x"></iframe>')
    assert "script" not in result.value.lower()
    assert "onclick" not in result.value.lower()
    assert "safe" in result.value
    assert result.blocked


def test_html_sanitizer_reescapes_entity_decoded_text():
    result = sanitize_html("<p>&lt;script&gt;alert(1)&lt;/script&gt;</p>")
    assert "&lt;script&gt;" in result.value
    assert "<script>" not in result.value.lower()


def test_notebook_sanitizer_drops_html_and_javascript_outputs():
    result = sanitize_notebook(json.dumps({"cells": [{"cell_type": "code", "outputs": [{"data": {"text/html": "<script>x</script>", "text/plain": "ok"}}]}]}))
    value = json.loads(result.value)
    assert "text/html" not in value["cells"][0]["outputs"][0].get("data", {})
    assert "text/plain" in value["cells"][0]["outputs"][0]["data"]
    assert result.removed


def test_svg_and_mermaid_reject_active_markup():
    assert sanitize_svg('<svg><script>alert(1)</script></svg>').blocked
    assert sanitize_mermaid("graph <script>").blocked
    assert sanitize_mermaid("graph LR\nA --> B").value.startswith("graph LR")
    assert sanitize_mermaid("graph LR\nclick A \"https://example.com\"").blocked


@pytest.mark.parametrize("value", ["../secret", "/absolute", "C:secret", "folder\\file", "CON/file.txt", "safe/file. "])
def test_windows_path_rules_reject_unsafe_paths(value: str):
    with pytest.raises(ValueError):
        validate_relative_path(value)


def test_course_lifecycle_cannot_skip_trust():
    gate = CoursePackageGate()
    record = gate.import_package({"course.yaml": b"schema_version: '1.0'"})
    assert record.lifecycle is PackageLifecycle.IMPORTED
    with pytest.raises(ValueError):
        gate.transition(record.package_id, PackageLifecycle.EXECUTABLE)
    assert gate.transition(record.package_id, PackageLifecycle.VALIDATED).lifecycle is PackageLifecycle.VALIDATED
    assert gate.transition(record.package_id, PackageLifecycle.TRUSTED).lifecycle is PackageLifecycle.TRUSTED


def test_zip_path_traversal_and_casefold_collision_are_rejected(tmp_path: Path):
    traversal = tmp_path / "traversal.zip"
    with zipfile.ZipFile(traversal, "w") as archive:
        archive.writestr("../escape.txt", "x")
    with pytest.raises(ValueError):
        inspect_zip(str(traversal))

    collision = tmp_path / "collision.zip"
    with zipfile.ZipFile(collision, "w") as archive:
        archive.writestr("Assets/data.txt", "x")
        archive.writestr("assets/DATA.TXT", "y")
    with pytest.raises(ValueError):
        inspect_zip(str(collision))


def test_zip_unicode_collision_size_and_compression_limits_are_rejected(tmp_path: Path):
    unicode_collision = tmp_path / "unicode-collision.zip"
    with zipfile.ZipFile(unicode_collision, "w") as archive:
        archive.writestr("café.txt", "x")
        archive.writestr("cafe\u0301.txt", "y")
    with pytest.raises(ValueError):
        inspect_zip(str(unicode_collision))

    oversized = tmp_path / "oversized.zip"
    with zipfile.ZipFile(oversized, "w") as archive:
        archive.writestr("data.bin", b"123456")
    with pytest.raises(ValueError):
        inspect_zip(str(oversized), max_bytes=5)

    compressed_bomb = tmp_path / "compressed-bomb.zip"
    with zipfile.ZipFile(compressed_bomb, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("repeated.txt", b"A" * 100_000)
    with pytest.raises(ValueError):
        inspect_zip(str(compressed_bomb))


def test_tauri_configuration_keeps_strict_csp_and_minimal_capability():
    root = Path(__file__).resolve().parents[2]
    config = json.loads((root / "apps/desktop/src-tauri/tauri.conf.json").read_text(encoding="utf-8"))
    capability = json.loads(
        (root / "apps/desktop/src-tauri/capabilities/default.json").read_text(encoding="utf-8")
    )
    csp = config["app"]["security"]["csp"]
    assert "script-src 'self'" in csp
    assert "unsafe-eval" not in csp
    assert "http:" not in csp.split("script-src", 1)[1]
    assert capability["permissions"] == ["core:default"]


def test_docker_command_is_argument_list_and_requires_digest(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    command = build_run_command(
        image="python@sha256:" + "a" * 64,
        workspace=workspace,
        command="python",
        args=["-m", "pytest"],
    )
    assert "--network=none" in command
    assert "--read-only" in command
    assert "--cap-drop=ALL" in command
    assert "--security-opt=no-new-privileges:true" in command
    assert "--tmpfs=/tmp:rw,noexec,nosuid,size=64m" in command
    assert "--log-driver=local" in command
    assert "--log-opt=max-size=1024k" in command
    assert "--log-opt=max-file=1" in command
    assert "--log-opt=compress=false" in command
    assert any(item.startswith("--mount=type=bind,") and not item.endswith(",rw") for item in command)
    assert "--privileged" not in command
    with pytest.raises(ValueError):
        build_run_command(image="python:3.12", workspace=workspace, command="python", args=[])
    with pytest.raises(ValueError):
        build_run_command(
            image="python@sha256:" + "a" * 64,
            workspace=workspace,
            command="python",
            args=[],
            policy=DockerPolicy(non_root_user="0:0"),
        )


def test_transfer_preview_is_single_use_and_hash_bound(tmp_path: Path):
    manager = TransferPreviewManager(tmp_path / "staging")
    preview = manager.create(
        purpose="tutor_hint",
        provider="test-provider",
        model="test-model",
        items=[("main.py", "L1_confirmed_send", b"print(1)")],
    )
    manager.approve(preview["id"])
    assert manager.consume(
        preview["id"],
        provider="test-provider",
        model="test-model",
        current_manifest_hash=preview["manifest_hash"],
    ) == [b"print(1)"]
    with pytest.raises(ValueError):
        manager.consume(
            preview["id"],
            provider="test-provider",
            model="test-model",
            current_manifest_hash=preview["manifest_hash"],
        )
    manager.finalize(preview["id"])
    assert not list((tmp_path / "staging").glob("*.bin"))


@pytest.mark.parametrize("mutation", ["change", "delete"])
def test_transfer_preview_rejects_changed_or_missing_staging_bytes(tmp_path: Path, mutation):
    manager = TransferPreviewManager(tmp_path / "staging")
    preview = manager.create(
        purpose="tutor_hint",
        provider="test-provider",
        model="test-model",
        items=[("main.py", "L1_confirmed_send", b"print(1)")],
    )
    manager.approve(preview["id"])
    internal = manager.previews[preview["id"]]
    staging_path = manager.staging_dir / internal["manifest"]["items"][0]["staging_name"]
    if mutation == "change":
        staging_path.write_bytes(b"print(2)")
    else:
        staging_path.unlink()

    with pytest.raises(ValueError, match="staging"):
        manager.consume(
            preview["id"],
            provider="test-provider",
            model="test-model",
            current_manifest_hash=preview["manifest_hash"],
        )
    assert internal["status"] == "invalidated"

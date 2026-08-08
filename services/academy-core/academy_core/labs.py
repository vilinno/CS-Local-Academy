from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, text

from .course_packages import read_package_archive
from .jobs import TERMINAL_STATUSES, request_hash
from .learning import now_utc, public_row
from .notebooks import (
    NOTEBOOK_FILENAME,
    NOTEBOOK_LAB_ID,
    NOTEBOOK_RUNNER_IMAGE,
    STARTER_NOTEBOOK,
    NotebookRejected,
    normalize_notebook_source,
    sanitize_executed_notebook,
)
from .runner import RunnerLimits, docker_available
from .storage.runtime import IdempotencyKeyReusedError, RuntimeStore
from .worker_probe import DockerJobSpec, DockerJobWorker


LAB_ID = "cs106a-u2-grid-path"
RUNNER_IMAGE = "python:3.12-slim"
WORKSPACE_FILES = {
    "python_project": ("solution.py",),
    "notebook": (NOTEBOOK_FILENAME,),
}
MAX_SNAPSHOT_FILE_BYTES = 256 * 1024
MAX_SNAPSHOT_TOTAL_BYTES = 512 * 1024

STARTER_SOLUTION = '''"""在二维网格中规划两步路径。"""


def plan_path(row: int, column: int) -> list[tuple[int, int]]:
    """先向东移动一格，再向南移动一格，返回经过的两个坐标。"""
    # 在这里完成实现。请保留函数名和参数。
    return []
'''

WORKSPACE_README = """# U2 网格路径实验

请在 `solution.py` 中完成 `plan_path(row, column)`：

1. 从给定坐标出发，先向东移动一格；
2. 再向南移动一格；
3. 返回依次经过的两个 `(row, column)` 坐标。

系统只会对不可变快照评分。修改文件后，请重新创建快照再运行测试。
"""

NOTEBOOK_README = """# U3 Notebook 基础实验

请在 `analysis.ipynb` 中完成或调整代码。每次运行都将：

1. 清除旧输出；
2. 使用全新 Python 3 kernel 从第一格开始执行；
3. 在断网、非 root、资源受限的容器中运行；
4. 仅公开纯文本输出，HTML、JavaScript、SVG 与 widget 会被丢弃。
"""

CASE_RUNNER = r'''from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


def main() -> None:
    spec = importlib.util.spec_from_file_location("student_solution", Path("/workspace/solution.py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("solution module unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    function = getattr(module, "plan_path", None)
    if not callable(function):
        raise RuntimeError("plan_path is not callable")
    actual = function(int(sys.argv[1]), int(sys.argv[2]))
    print("ACADEMY_RESULT:" + json.dumps(actual, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
'''

GRADER_TEMPLATE = r'''from __future__ import annotations

import json
import subprocess
from pathlib import Path

INCLUDE_HIDDEN = __INCLUDE_HIDDEN__
CASES = [
    {"public_id": "public-origin", "visibility": "public", "row": 0, "column": 0, "expected": [[0, 1], [1, 1]]},
    {"public_id": "public-offset", "visibility": "public", "row": 2, "column": 4, "expected": [[2, 5], [3, 5]]},
    {"public_id": "hidden-1", "visibility": "hidden", "row": -3, "column": 8, "expected": [[-3, 9], [-2, 9]]},
]


def run_case(case):
    try:
        completed = subprocess.run(
            ["python", "/workspace/case_runner.py", str(case["row"]), str(case["column"])],
            cwd="/workspace",
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return "error", "运行超时，请检查循环是否可以结束。"
    marker = "ACADEMY_RESULT:"
    line = next((item for item in reversed(completed.stdout.splitlines()) if item.startswith(marker)), None)
    if completed.returncode != 0 or line is None:
        return "error", "程序未能完成该用例。"
    try:
        actual = json.loads(line[len(marker):])
    except json.JSONDecodeError:
        return "error", "返回值无法被评分器读取。"
    if actual == case["expected"]:
        return "passed", "通过。"
    if case["visibility"] == "hidden":
        return "failed", "一个隐藏边界用例未通过，请重新检查坐标变化规则。"
    return "failed", "公开用例未通过，请核对移动顺序与返回的坐标数量。"


selected = [case for case in CASES if INCLUDE_HIDDEN or case["visibility"] == "public"]
results = []
score = 0
for case in selected:
    status, message = run_case(case)
    points = 1 if status == "passed" else 0
    score += points
    results.append(
        {
            "public_id": case["public_id"],
            "visibility": case["visibility"],
            "status": status,
            "points": points,
            "max_points": 1,
            "message": message,
        }
    )

payload = {
    "score": score,
    "max_score": len(selected),
    "summary": "全部用例通过。" if score == len(selected) else "仍有用例需要修正。",
    "cases": results,
}
Path("/workspace/result.json").write_text(
    json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
    encoding="utf-8",
)
'''

COURSE_GRADER_TEMPLATE = r'''from __future__ import annotations

import json
import subprocess
from pathlib import Path

COMMAND = __COMMAND_JSON__

try:
    completed = subprocess.run(
        COMMAND,
        cwd="/workspace",
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    passed = completed.returncode == 0
    status = "passed" if passed else "failed"
    message = (
        "课程包公开测试全部通过。"
        if passed
        else "课程包公开测试未通过；请回到公开测试名称和实验要求检查现象。"
    )
except Exception:
    passed = False
    status = "error"
    message = "课程包公开测试未能安全完成。"

payload = {
    "score": 1 if passed else 0,
    "max_score": 1,
    "summary": "公开测试通过。" if passed else "公开测试仍需修正。",
    "cases": [
        {
            "public_id": "visible-suite",
            "visibility": "public",
            "status": status,
            "points": 1 if passed else 0,
            "max_points": 1,
            "message": message,
        }
    ],
}
Path("/workspace/result.json").write_text(
    json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
    encoding="utf-8",
)
'''


class LabNotFound(ValueError):
    pass


class LabConflict(ValueError):
    pass


class RunnerUnavailable(RuntimeError):
    pass


def _is_reparse_point(path: Path) -> bool:
    try:
        attributes = path.stat(follow_symlinks=False).st_file_attributes
    except AttributeError:
        return False
    return bool(attributes & 0x400)


def _digest_suffix(value: str) -> str | None:
    marker = "sha256:"
    if marker not in value:
        return None
    suffix = value.rsplit(marker, 1)[1].strip()
    return suffix if len(suffix) == 64 else None


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


class LabService:
    """M4/M6 PythonProjectRunner 与 NotebookRunner 纵向切片。

    普通 API 只接触 opaque workspace/snapshot/test-run ID。绝对路径、评分器和
    隐藏输入仅存在于教学核心私有目录及受限容器生命周期内。
    """

    def __init__(self, engine: Engine, data_dir: Path, store: RuntimeStore):
        self.engine = engine
        self.data_dir = data_dir.resolve()
        self.workspaces_dir = self.data_dir / "workspaces"
        self.snapshots_dir = self.data_dir / "snapshots"
        self.jobs_dir = self.data_dir / "runner-jobs"
        for directory in (self.workspaces_dir, self.snapshots_dir, self.jobs_dir):
            directory.mkdir(parents=True, exist_ok=True)
        self.store = store
        self.worker = DockerJobWorker(store)
        self._finalizers: dict[str, threading.Thread] = {}
        self._image_digest: str | None = None
        self._notebook_image_digest: str | None = None
        self._seed_lab()

    def _seed_lab(self) -> None:
        timestamp = now_utc()
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT OR IGNORE INTO lab_definitions
                    (id, course_id, title, summary, runner_type, created_at)
                    VALUES (:id, :course_id, :title, :summary, 'python_project', :created_at)
                    """
                ),
                {
                    "id": LAB_ID,
                    "course_id": "cs-local-starter",
                    "title": "U2 网格路径实验",
                    "summary": "用两个坐标变化验证状态更新、不可变快照和公开/隐藏测试。",
                    "created_at": timestamp,
                },
            )
            connection.execute(
                text(
                    """
                    INSERT OR IGNORE INTO lab_definitions
                    (id, course_id, title, summary, runner_type, created_at)
                    VALUES (:id, :course_id, :title, :summary, 'notebook', :created_at)
                    """
                ),
                {
                    "id": NOTEBOOK_LAB_ID,
                    "course_id": "cs-local-starter",
                    "title": "U3 Notebook 基础实验",
                    "summary": "验证全新 kernel、从头执行、输出清洗与受限容器。",
                    "created_at": timestamp,
                },
            )

    def definitions(self) -> list[dict[str, Any]]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                text(
                    """
                    SELECT d.id, d.course_id, d.title, d.summary, d.runner_type,
                           d.source_kind, d.learning_task_id, d.created_at,
                           w.id AS workspace_id, w.status AS workspace_status
                    FROM lab_definitions d
                    LEFT JOIN lab_workspaces w ON w.lab_definition_id = d.id
                      AND w.status IN ('ready', 'running')
                    ORDER BY d.created_at, d.id
                    """
                )
            ).all()
        return [public_row(row) for row in rows]

    def _package_files(self, course_id: str) -> dict[str, bytes]:
        with self.engine.connect() as connection:
            row = connection.execute(
                text(
                    """
                    SELECT validation_report_json, lifecycle_status
                    FROM course_packages WHERE id = :id
                    """
                ),
                {"id": course_id},
            ).first()
        if not row or row.lifecycle_status not in {"Executable", "Active"}:
            raise LabConflict("课程包没有执行授权。")
        report = json.loads(row.validation_report_json)
        relative_archive = Path(str(report.get("archive_path", "")))
        if (
            not relative_archive.parts
            or relative_archive.is_absolute()
            or ".." in relative_archive.parts
        ):
            raise LabConflict("课程包归档索引无效。")
        archive_path = (self.data_dir / relative_archive).resolve()
        package_root = (self.data_dir / "course-packages").resolve()
        if package_root not in archive_path.parents:
            raise LabConflict("课程包归档越过受管理目录。")
        return read_package_archive(archive_path)

    def create_workspace(self, lab_definition_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            definition = connection.execute(
                text("SELECT * FROM lab_definitions WHERE id = :id"),
                {"id": lab_definition_id},
            ).first()
            existing = connection.execute(
                text(
                    """
                    SELECT id FROM lab_workspaces
                    WHERE lab_definition_id = :lab_id AND status IN ('ready', 'running')
                    ORDER BY created_at LIMIT 1
                    """
                ),
                {"lab_id": lab_definition_id},
            ).first()
        if not definition:
            raise LabNotFound("实验定义不存在。")
        if existing:
            return self.workspace(existing.id)

        workspace_id = str(uuid.uuid4())
        workspace_path = self.workspaces_dir / workspace_id
        workspace_path.mkdir(parents=False, exist_ok=False)
        try:
            if definition.source_kind == "course_package":
                definition_value = json.loads(definition.definition_json or "{}")
                package_files = self._package_files(definition.course_id)
                starter_dir = str(definition_value["starter_dir"]).rstrip("/")
                for relative_name in definition_value.get("starter_files", []):
                    source_name = f"{starter_dir}/{relative_name}"
                    if source_name not in package_files:
                        raise LabConflict(f"课程包 starter 文件缺失：{relative_name}")
                    target = workspace_path / Path(relative_name)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(package_files[source_name])
                readme = None
            elif definition.runner_type == "notebook":
                notebook = json.dumps(STARTER_NOTEBOOK, ensure_ascii=False, indent=2)
                (workspace_path / NOTEBOOK_FILENAME).write_text(
                    notebook,
                    encoding="utf-8",
                    newline="\n",
                )
                readme = NOTEBOOK_README
            else:
                (workspace_path / "solution.py").write_text(
                    STARTER_SOLUTION,
                    encoding="utf-8",
                    newline="\n",
                )
                readme = WORKSPACE_README
            if readme is not None:
                (workspace_path / "README.md").write_text(
                    readme,
                    encoding="utf-8",
                    newline="\n",
                )
            timestamp = now_utc()
            with self.engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO lab_workspaces
                        (id, lab_definition_id, status, created_at, updated_at)
                        VALUES (:id, :lab_id, 'ready', :now, :now)
                        """
                    ),
                    {"id": workspace_id, "lab_id": lab_definition_id, "now": timestamp},
                )
        except Exception:
            shutil.rmtree(workspace_path, ignore_errors=True)
            raise
        return self.workspace(workspace_id)

    def workspace(self, workspace_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(
                text(
                    """
                    SELECT w.*, d.title AS lab_title, d.summary AS lab_summary,
                           d.runner_type, d.source_kind, d.definition_json,
                           d.learning_task_id
                    FROM lab_workspaces w
                    JOIN lab_definitions d ON d.id = w.lab_definition_id
                    WHERE w.id = :id
                    """
                ),
                {"id": workspace_id},
            ).first()
        if not row:
            raise LabNotFound("实验工作区不存在。")
        value = public_row(row)
        definition_json = value.pop("definition_json", None)
        if value["source_kind"] == "course_package":
            definition = json.loads(definition_json or "{}")
            value["editable_files"] = list(definition.get("editable_files", []))
            value["snapshot_files"] = list(definition.get("snapshot_files", []))
        else:
            value["editable_files"] = list(WORKSPACE_FILES[value["runner_type"]])
            value["snapshot_files"] = list(WORKSPACE_FILES[value["runner_type"]])
        return value

    def resolve_workspace_path(self, workspace_id: str) -> Path:
        self.workspace(workspace_id)
        expected = self.workspaces_dir / workspace_id
        try:
            resolved = expected.resolve(strict=True)
            root = self.workspaces_dir.resolve(strict=True)
        except OSError as exc:
            raise LabNotFound("实验工作区文件不可用。") from exc
        if resolved.parent != root or resolved.name != workspace_id or _is_reparse_point(resolved):
            raise LabConflict("实验工作区边界校验失败。")
        return resolved

    def create_snapshot(self, workspace_id: str) -> dict[str, Any]:
        workspace_path = self.resolve_workspace_path(workspace_id)
        workspace = self.workspace(workspace_id)
        runner_type = workspace["runner_type"]
        files: list[dict[str, Any]] = []
        contents: dict[str, bytes] = {}
        total_bytes = 0
        for relative_name in workspace["snapshot_files"]:
            candidate = workspace_path / relative_name
            try:
                metadata = candidate.stat(follow_symlinks=False)
                resolved = candidate.resolve(strict=True)
            except OSError as exc:
                raise LabConflict(f"快照文件缺失：{relative_name}") from exc
            if (
                candidate.is_symlink()
                or _is_reparse_point(candidate)
                or not candidate.is_file()
                or workspace_path not in resolved.parents
            ):
                raise LabConflict("快照包含越界、链接或重解析点。")
            if metadata.st_size > MAX_SNAPSHOT_FILE_BYTES:
                raise LabConflict("单个快照文件超过大小限制。")
            content = candidate.read_bytes()
            if runner_type == "notebook":
                try:
                    content = normalize_notebook_source(content)
                except NotebookRejected as exc:
                    raise LabConflict(str(exc)) from exc
            total_bytes += len(content)
            if total_bytes > MAX_SNAPSHOT_TOTAL_BYTES:
                raise LabConflict("快照总大小超过限制。")
            digest = hashlib.sha256(content).hexdigest()
            files.append({"path": relative_name, "size": len(content), "sha256": digest})
            contents[relative_name] = content

        manifest = {"schema_version": 1, "workspace_id": workspace_id, "files": files}
        manifest_bytes = _canonical_json(manifest)
        manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
        with self.engine.connect() as connection:
            existing = connection.execute(
                text(
                    """
                    SELECT * FROM workspace_snapshots
                    WHERE workspace_id = :workspace_id AND manifest_hash = :manifest_hash
                    """
                ),
                {"workspace_id": workspace_id, "manifest_hash": manifest_hash},
            ).first()
        if existing:
            return self._public_snapshot(existing)

        snapshot_id = str(uuid.uuid4())
        staging_path = self.snapshots_dir / f".{snapshot_id}.staging"
        final_path = self.snapshots_dir / snapshot_id
        staging_path.mkdir(parents=False, exist_ok=False)
        try:
            for relative_name, content in contents.items():
                target = staging_path / relative_name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
            (staging_path / "manifest.json").write_bytes(manifest_bytes)
            os.replace(staging_path, final_path)
            with self.engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO workspace_snapshots
                        (id, workspace_id, manifest_hash, file_count, total_bytes, created_at)
                        VALUES (:id, :workspace_id, :manifest_hash, :file_count, :total_bytes, :now)
                        """
                    ),
                    {
                        "id": snapshot_id,
                        "workspace_id": workspace_id,
                        "manifest_hash": manifest_hash,
                        "file_count": len(files),
                        "total_bytes": total_bytes,
                        "now": now_utc(),
                    },
                )
        except Exception:
            shutil.rmtree(staging_path, ignore_errors=True)
            shutil.rmtree(final_path, ignore_errors=True)
            raise
        return self.snapshot(snapshot_id)

    @staticmethod
    def _public_snapshot(row: Any) -> dict[str, Any]:
        value = public_row(row)
        return {
            "id": value["id"],
            "workspace_id": value["workspace_id"],
            "manifest_hash": value["manifest_hash"],
            "file_count": value["file_count"],
            "total_bytes": value["total_bytes"],
            "created_at": value["created_at"],
        }

    def snapshot(self, snapshot_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(
                text("SELECT * FROM workspace_snapshots WHERE id = :id"),
                {"id": snapshot_id},
            ).first()
        if not row:
            raise LabNotFound("工作区快照不存在。")
        return self._public_snapshot(row)

    def snapshots(self, workspace_id: str) -> list[dict[str, Any]]:
        self.workspace(workspace_id)
        with self.engine.connect() as connection:
            rows = connection.execute(
                text(
                    """
                    SELECT * FROM workspace_snapshots
                    WHERE workspace_id = :workspace_id
                    ORDER BY created_at DESC
                    """
                ),
                {"workspace_id": workspace_id},
            ).all()
        return [self._public_snapshot(row) for row in rows]

    def _resolve_image_digest(self, runner_type: str) -> str:
        cached = self._notebook_image_digest if runner_type == "notebook" else self._image_digest
        if cached:
            return cached
        if runner_type == "notebook":
            configured = os.environ.get(
                "ACADEMY_NOTEBOOK_RUNNER_IMAGE",
                NOTEBOOK_RUNNER_IMAGE,
            )
        else:
            configured = os.environ.get("ACADEMY_RUNNER_IMAGE", RUNNER_IMAGE)
        if "@sha256:" in configured or configured.startswith("sha256:"):
            if runner_type == "notebook":
                self._notebook_image_digest = configured
            else:
                self._image_digest = configured
            return configured
        inspected = subprocess.run(
            [
                "docker",
                "image",
                "inspect",
                configured,
                "--format",
                "{{json .RepoDigests}}|{{.Id}}",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if inspected.returncode != 0:
            runner_name = "Notebook" if runner_type == "notebook" else "Python"
            raise RunnerUnavailable(f"本机没有已登记的 {runner_name} Runner 镜像。")
        try:
            repo_digests_raw, image_id = inspected.stdout.strip().split("|", 1)
            digests = json.loads(repo_digests_raw)
        except (json.JSONDecodeError, ValueError) as exc:
            raise RunnerUnavailable("无法确认 Runner 镜像摘要。") from exc
        digest = next(
            (item for item in digests if isinstance(item, str) and "@sha256:" in item),
            None,
        )
        if not digest and image_id.startswith("sha256:"):
            digest = image_id
        if not digest:
            raise RunnerUnavailable("Runner 镜像没有可固定的摘要。")
        if runner_type == "notebook":
            self._notebook_image_digest = digest
        else:
            self._image_digest = digest
        return digest

    def start_run(
        self,
        workspace_id: str,
        snapshot_id: str,
        *,
        kind: str,
        reflection: str | None,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        if kind not in {"run", "test"}:
            raise LabConflict("实验运行类型无效。")
        if kind == "test" and (reflection is None or len(reflection.strip()) < 3):
            raise LabConflict("正式测试前请先写下本次尝试与判断。")
        workspace = self.workspace(workspace_id)
        snapshot = self.snapshot(snapshot_id)
        if snapshot["workspace_id"] != workspace_id:
            raise LabConflict("快照不属于该工作区。")
        if not docker_available():
            raise RunnerUnavailable("Docker Desktop 不可用；非实验学习仍可继续。")
        runner_type = workspace["runner_type"]
        with self.engine.connect() as connection:
            definition_row = connection.execute(
                text(
                    """
                    SELECT d.*
                    FROM lab_workspaces w
                    JOIN lab_definitions d ON d.id = w.lab_definition_id
                    WHERE w.id = :workspace_id
                    """
                ),
                {"workspace_id": workspace_id},
            ).one()
        package_definition = (
            json.loads(definition_row.definition_json or "{}")
            if definition_row.source_kind == "course_package"
            else None
        )
        image = self._resolve_image_digest(runner_type)
        if package_definition:
            expected_digest = _digest_suffix(
                str(package_definition.get("runner_image_digest", ""))
            )
            actual_digest = _digest_suffix(image)
            if not expected_digest or expected_digest != actual_digest:
                raise RunnerUnavailable("本机 Runner 镜像与课程包固定摘要不一致。")
        payload = {
            "workspace_id": workspace_id,
            "snapshot_id": snapshot_id,
            "kind": kind,
            "reflection": reflection.strip() if reflection else None,
            "manifest_hash": snapshot["manifest_hash"],
            "definition_hash": definition_row.definition_hash,
        }
        job = self.store.create_job(
            job_type=f"{runner_type}_{kind}",
            request_hash=request_hash(payload),
            idempotency_key=idempotency_key,
        )
        with self.engine.connect() as connection:
            existing = connection.execute(
                text("SELECT id FROM test_runs WHERE job_id = :job_id"),
                {"job_id": job["id"]},
            ).first()
        if existing:
            return self.test_run(existing.id)

        run_id = str(uuid.uuid4())
        job_path = self.jobs_dir / job["id"]
        job_path.mkdir(parents=False, exist_ok=False)
        snapshot_path = self.snapshots_dir / snapshot_id
        try:
            if package_definition:
                for relative_name in workspace["snapshot_files"]:
                    source = snapshot_path / relative_name
                    target = job_path / relative_name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
                package_files = self._package_files(definition_row.course_id)
                tests_root = str(package_definition["visible_tests_path"]).rstrip("/")
                for relative_name in package_definition.get("visible_test_files", []):
                    source_name = f"{tests_root}/{relative_name}"
                    if source_name not in package_files:
                        raise LabConflict(f"课程包公开测试文件缺失：{relative_name}")
                    target = job_path / "tests" / relative_name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(package_files[source_name])
                command_value = package_definition.get("command", {})
                executable = command_value.get("executable")
                command_args = command_value.get("args", [])
                if not isinstance(executable, str) or not isinstance(command_args, list):
                    raise LabConflict("课程包实验命令无效。")
                grader = COURSE_GRADER_TEMPLATE.replace(
                    "__COMMAND_JSON__",
                    json.dumps(
                        [executable, *command_args],
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                )
                (job_path / "course_grader.py").write_text(
                    grader,
                    encoding="utf-8",
                    newline="\n",
                )
                command = "python"
                args = ["/workspace/course_grader.py"]
                configured_limits = package_definition.get("limits", {})
                limits = RunnerLimits(
                    timeout_seconds=max(
                        1,
                        min(int(configured_limits.get("timeout_seconds", 30)), 120),
                    ),
                    memory_mb=max(
                        64,
                        min(int(configured_limits.get("memory_mb", 256)), 1024),
                    ),
                    cpu_count=max(
                        0.25,
                        min(float(configured_limits.get("cpu", 1.0)), 2.0),
                    ),
                    pids_limit=max(
                        16,
                        min(int(configured_limits.get("pids", 64)), 128),
                    ),
                    tmpfs_mb=64,
                    output_bytes=max(
                        4096,
                        min(int(configured_limits.get("output_bytes", 65536)), 262144),
                    ),
                )
            elif runner_type == "notebook":
                shutil.copyfile(
                    snapshot_path / NOTEBOOK_FILENAME,
                    job_path / NOTEBOOK_FILENAME,
                )
                command = "python"
                args = ["/opt/academy/execute_notebook.py"]
                limits = RunnerLimits(
                    timeout_seconds=30,
                    memory_mb=256,
                    cpu_count=1.0,
                    pids_limit=64,
                    tmpfs_mb=64,
                    output_bytes=64 * 1024,
                )
            else:
                shutil.copyfile(snapshot_path / "solution.py", job_path / "solution.py")
                (job_path / "case_runner.py").write_text(
                    CASE_RUNNER,
                    encoding="utf-8",
                    newline="\n",
                )
                grader = GRADER_TEMPLATE.replace(
                    "__INCLUDE_HIDDEN__",
                    "True" if kind == "test" else "False",
                )
                (job_path / "grader.py").write_text(grader, encoding="utf-8", newline="\n")
                command = "python"
                args = ["/workspace/grader.py"]
                limits = RunnerLimits(
                    timeout_seconds=15,
                    memory_mb=128,
                    cpu_count=0.5,
                    pids_limit=32,
                    tmpfs_mb=16,
                    output_bytes=64 * 1024,
                )
            with self.engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO test_runs
                        (id, workspace_id, snapshot_id, job_id, kind, status, reflection,
                         public_summary_json, runner_image_digest, created_at)
                        VALUES (:id, :workspace_id, :snapshot_id, :job_id, :kind, 'queued',
                                :reflection, '{}', :runner_image_digest, :now)
                        """
                    ),
                    {
                        "id": run_id,
                        "workspace_id": workspace_id,
                        "snapshot_id": snapshot_id,
                        "job_id": job["id"],
                        "kind": kind,
                        "reflection": payload["reflection"],
                        "runner_image_digest": image,
                        "now": now_utc(),
                    },
                )
                connection.execute(
                    text(
                        """
                        UPDATE lab_workspaces SET status = 'running', updated_at = :now
                        WHERE id = :id
                        """
                    ),
                    {"id": workspace_id, "now": now_utc()},
                )
            spec = DockerJobSpec(
                image=image,
                workspace=job_path.resolve(),
                command=command,
                args=args,
                limits=limits,
            )
            self.worker.start(job["id"], spec)
            with self.engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE test_runs SET status = 'running', started_at = :now WHERE id = :id"
                    ),
                    {"id": run_id, "now": now_utc()},
                )
            finalizer = threading.Thread(
                target=self._finalize_when_terminal,
                args=(run_id, job["id"], workspace_id, job_path),
                daemon=True,
                name=f"academy-lab-finalizer-{job['id']}",
            )
            self._finalizers[job["id"]] = finalizer
            finalizer.start()
        except Exception:
            with self.engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        UPDATE test_runs
                        SET status = 'failed', error_code = 'RUNNER_START_FAILED', finished_at = :now
                        WHERE id = :id
                        """
                    ),
                    {"id": run_id, "now": now_utc()},
                )
                connection.execute(
                    text(
                        "UPDATE lab_workspaces SET status = 'needs_attention', updated_at = :now WHERE id = :id"
                    ),
                    {"id": workspace_id, "now": now_utc()},
                )
            shutil.rmtree(job_path, ignore_errors=True)
            raise
        return self.test_run(run_id)

    def _finalize_when_terminal(
        self,
        run_id: str,
        job_id: str,
        workspace_id: str,
        job_path: Path,
    ) -> None:
        try:
            while True:
                job = self.store.get_job(job_id)
                if not job or job["status"] in TERMINAL_STATUSES:
                    break
                time.sleep(0.05)
            if job and job["status"] == "completed":
                self._persist_result(run_id, workspace_id, job_path)
            else:
                status = job["status"] if job else "interrupted"
                error_code = (job or {}).get("error_code") or "RUNNER_INTERRUPTED"
                with self.engine.begin() as connection:
                    connection.execute(
                        text(
                            """
                            UPDATE test_runs
                            SET status = :status, error_code = :error_code, finished_at = :now
                            WHERE id = :id
                            """
                        ),
                        {
                            "id": run_id,
                            "status": status,
                            "error_code": error_code,
                            "now": now_utc(),
                        },
                    )
                    connection.execute(
                        text(
                            """
                            UPDATE lab_workspaces
                            SET status = 'needs_attention', updated_at = :now WHERE id = :id
                            """
                        ),
                        {"id": workspace_id, "now": now_utc()},
                    )
        finally:
            self._finalizers.pop(job_id, None)
            shutil.rmtree(job_path, ignore_errors=True)

    def _persist_result(self, run_id: str, workspace_id: str, job_path: Path) -> None:
        result_path = job_path / "result.json"
        try:
            raw = result_path.read_bytes()
            if len(raw) > 64 * 1024:
                raise ValueError("result bundle too large")
            result = json.loads(raw.decode("utf-8"))
            score = int(result["score"])
            max_score = int(result["max_score"])
            cases = result["cases"]
            if (
                not isinstance(cases, list)
                or not 1 <= len(cases) <= 10
                or not 0 <= score <= max_score <= 10
            ):
                raise ValueError("invalid result shape")
            sanitized_cases = []
            hidden_index = 0
            for case in cases:
                visibility = case.get("visibility")
                status = case.get("status")
                if visibility not in {"public", "hidden"} or status not in {"passed", "failed", "error"}:
                    raise ValueError("invalid case")
                points = int(case["points"])
                max_points = int(case["max_points"])
                if max_points != 1 or points not in {0, 1} or (status == "passed") != (points == 1):
                    raise ValueError("invalid case score")
                message = str(case.get("message", ""))[:400]
                public_id = str(case["public_id"])[:64]
                if visibility == "hidden":
                    hidden_index += 1
                    public_id = f"hidden-{hidden_index}"
                    message = (
                        "通过。"
                        if status == "passed"
                        else "一个隐藏边界用例未通过，请重新检查坐标变化规则。"
                        if status == "failed"
                        else "隐藏用例执行失败。"
                    )
                sanitized_cases.append(
                    {
                        "id": str(uuid.uuid4()),
                        "public_id": public_id,
                        "visibility": visibility,
                        "status": status,
                        "points": points,
                        "max_points": max_points,
                        "message": message,
                    }
                )
            if score != sum(item["points"] for item in sanitized_cases):
                raise ValueError("score does not match cases")
            if max_score != sum(item["max_points"] for item in sanitized_cases):
                raise ValueError("max score does not match cases")
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            with self.engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        UPDATE test_runs
                        SET status = 'failed', error_code = 'RESULT_BUNDLE_INVALID', finished_at = :now
                        WHERE id = :id
                        """
                    ),
                    {"id": run_id, "now": now_utc()},
                )
                connection.execute(
                    text(
                        "UPDATE lab_workspaces SET status = 'needs_attention', updated_at = :now WHERE id = :id"
                    ),
                    {"id": workspace_id, "now": now_utc()},
                )
            return

        notebook_output_json: str | None = None
        executed_notebook = job_path / "executed.ipynb"
        if executed_notebook.is_file():
            try:
                notebook_output = sanitize_executed_notebook(executed_notebook.read_bytes())
                notebook_output_json = json.dumps(
                    notebook_output,
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            except (OSError, NotebookRejected):
                with self.engine.begin() as connection:
                    connection.execute(
                        text(
                            """
                            UPDATE test_runs
                            SET status = 'failed', error_code = 'NOTEBOOK_OUTPUT_INVALID',
                                finished_at = :now
                            WHERE id = :id
                            """
                        ),
                        {"id": run_id, "now": now_utc()},
                    )
                    connection.execute(
                        text(
                            "UPDATE lab_workspaces SET status = 'needs_attention', "
                            "updated_at = :now WHERE id = :id"
                        ),
                        {"id": workspace_id, "now": now_utc()},
                    )
                return

        passed = score == max_score
        summary = {
            "message": "全部用例通过。" if passed else "仍有用例需要修正。",
            "passed": passed,
        }
        with self.engine.begin() as connection:
            connection.execute(
                text("DELETE FROM test_run_cases WHERE test_run_id = :id"),
                {"id": run_id},
            )
            for case in sanitized_cases:
                connection.execute(
                    text(
                        """
                        INSERT INTO test_run_cases
                        (id, test_run_id, public_id, visibility, status, points, max_points, message)
                        VALUES (:id, :run_id, :public_id, :visibility, :status, :points, :max_points, :message)
                        """
                    ),
                    {"run_id": run_id, **case},
                )
            connection.execute(
                text(
                    """
                    UPDATE test_runs
                    SET status = 'completed', score = :score, max_score = :max_score,
                        public_summary_json = :summary,
                        notebook_output_json = :notebook_output_json, finished_at = :now
                    WHERE id = :id
                    """
                ),
                {
                    "id": run_id,
                    "score": score,
                    "max_score": max_score,
                    "summary": json.dumps(summary, ensure_ascii=False, separators=(",", ":")),
                    "notebook_output_json": notebook_output_json,
                    "now": now_utc(),
                },
            )
            connection.execute(
                text(
                    "UPDATE lab_workspaces SET status = 'ready', updated_at = :now WHERE id = :id"
                ),
                {"id": workspace_id, "now": now_utc()},
            )
            run = connection.execute(
                text(
                    """
                    SELECT r.kind, r.reflection, r.runner_image_digest, d.runner_type,
                           d.course_id, d.learning_task_id, d.source_kind
                    FROM test_runs r
                    JOIN lab_workspaces w ON w.id = r.workspace_id
                    JOIN lab_definitions d ON d.id = w.lab_definition_id
                    WHERE r.id = :id
                    """
                ),
                {"id": run_id},
            ).first()
            if passed and run and run.kind == "test" and run.runner_type == "python_project":
                task_id = run.learning_task_id or "starter-lab"
                course_id = run.course_id or "cs-local-starter"
                connection.execute(
                    text(
                        """
                        UPDATE learning_tasks
                        SET status = 'completed', completed_at = COALESCE(completed_at, :completed_at)
                        WHERE id = :task_id
                        """
                    ),
                    {"task_id": task_id, "completed_at": now_utc()},
                )
                connection.execute(
                    text(
                        """
                        INSERT INTO mastery_evidence
                        (id, course_id, task_id, evidence_type, payload_json, created_at)
                        VALUES (:id, :course_id, :task_id, 'lab_test',
                                :payload_json, :created_at)
                        """
                    ),
                    {
                        "id": str(uuid.uuid4()),
                        "course_id": course_id,
                        "task_id": task_id,
                        "payload_json": json.dumps(
                            {
                                "test_run_id": run_id,
                                "score": score,
                                "max_score": max_score,
                                "reflection_recorded": bool(run.reflection),
                                "runner_image_digest": run.runner_image_digest,
                            },
                            ensure_ascii=False,
                            separators=(",", ":"),
                        ),
                        "created_at": now_utc(),
                    },
                )
                if run.learning_task_id:
                    connection.execute(
                        text(
                            """
                            INSERT OR IGNORE INTO review_tasks
                            (id, course_id, prompt, status, due_at)
                            VALUES (:id, :course_id, :prompt, 'pending', :due_at)
                            """
                        ),
                        {
                            "id": f"review-{task_id}",
                            "course_id": course_id,
                            "prompt": (
                                "不查看旧代码：说明实验通过依赖的两个环境事实，"
                                "并写出遇到运行失败时先收集的三条现象。"
                            ),
                            "due_at": now_utc() + timedelta(days=2),
                        },
                    )
            elif passed and run and run.kind == "test" and run.runner_type == "notebook":
                connection.execute(
                    text(
                        """
                        INSERT INTO mastery_evidence
                        (id, course_id, task_id, evidence_type, payload_json, created_at)
                        VALUES (:id, 'cs-local-starter', NULL, 'notebook_execution',
                                :payload_json, :created_at)
                        """
                    ),
                    {
                        "id": str(uuid.uuid4()),
                        "payload_json": json.dumps(
                            {
                                "test_run_id": run_id,
                                "score": score,
                                "max_score": max_score,
                                "reflection_recorded": bool(run.reflection),
                                "runner_image_digest": run.runner_image_digest,
                                "public_output_sanitized": notebook_output_json is not None,
                            },
                            ensure_ascii=False,
                            separators=(",", ":"),
                        ),
                        "created_at": now_utc(),
                    },
                )

    def test_run(self, run_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(
                text(
                    """
                    SELECT id, workspace_id, snapshot_id, job_id, kind, status, score,
                           max_score, public_summary_json, runner_image_digest, error_code, created_at,
                           started_at, finished_at
                    FROM test_runs WHERE id = :id
                    """
                ),
                {"id": run_id},
            ).first()
        if not row:
            raise LabNotFound("测试运行不存在。")
        value = public_row(row)
        value["summary"] = json.loads(value.pop("public_summary_json"))
        value["events_path"] = f"/api/v1/jobs/{value['job_id']}/events"
        return value

    def test_cases(self, run_id: str) -> list[dict[str, Any]]:
        self.test_run(run_id)
        with self.engine.connect() as connection:
            rows = connection.execute(
                text(
                    """
                    SELECT public_id, visibility, status, points, max_points, message
                    FROM test_run_cases
                    WHERE test_run_id = :run_id
                    ORDER BY CASE visibility WHEN 'public' THEN 0 ELSE 1 END, public_id
                    """
                ),
                {"run_id": run_id},
            ).all()
        return [public_row(row) for row in rows]

    def notebook_output(self, run_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(
                text(
                    """
                    SELECT d.runner_type, r.status, r.notebook_output_json
                    FROM test_runs r
                    JOIN lab_workspaces w ON w.id = r.workspace_id
                    JOIN lab_definitions d ON d.id = w.lab_definition_id
                    WHERE r.id = :id
                    """
                ),
                {"id": run_id},
            ).first()
        if not row:
            raise LabNotFound("测试运行不存在。")
        if row.runner_type != "notebook" or row.status != "completed" or not row.notebook_output_json:
            raise LabConflict("Notebook 公开输出尚不可用。")
        return json.loads(row.notebook_output_json)

    def owns_job(self, job_id: str) -> bool:
        with self.engine.connect() as connection:
            return bool(
                connection.execute(
                    text("SELECT 1 FROM test_runs WHERE job_id = :job_id"),
                    {"job_id": job_id},
                ).first()
            )

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        job = self.worker.cancel(job_id)
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    """
                    UPDATE test_runs
                    SET status = :status, error_code = 'RUNNER_CANCELLED', finished_at = :now
                    WHERE job_id = :job_id
                    """
                ),
                {"job_id": job_id, "status": job["status"], "now": now_utc()},
            )
            connection.execute(
                text(
                    """
                    UPDATE lab_workspaces SET status = 'needs_attention', updated_at = :now
                    WHERE id = (SELECT workspace_id FROM test_runs WHERE job_id = :job_id)
                    """
                ),
                {"job_id": job_id, "now": now_utc()},
            )
        return job

    def reconcile(self, interrupted_job_ids: list[str]) -> None:
        lab_jobs = [job_id for job_id in interrupted_job_ids if self.owns_job(job_id)]
        if not lab_jobs:
            return
        if docker_available():
            try:
                self.worker.cleanup_job_ids(lab_jobs)
            except RuntimeError:
                pass
        with self.engine.begin() as connection:
            for job_id in lab_jobs:
                connection.execute(
                    text(
                        """
                        UPDATE test_runs
                        SET status = 'interrupted', error_code = 'RUNNER_INTERRUPTED', finished_at = :now
                        WHERE job_id = :job_id
                        """
                    ),
                    {"job_id": job_id, "now": now_utc()},
                )
                connection.execute(
                    text(
                        """
                        UPDATE lab_workspaces SET status = 'needs_attention', updated_at = :now
                        WHERE id = (SELECT workspace_id FROM test_runs WHERE job_id = :job_id)
                        """
                    ),
                    {"job_id": job_id, "now": now_utc()},
                )

    def shutdown(self) -> None:
        with self.engine.connect() as connection:
            active = connection.execute(
                text(
                    """
                    SELECT job_id FROM test_runs
                    WHERE status IN ('queued', 'running')
                    """
                )
            ).all()
        for row in active:
            try:
                self.cancel_job(row.job_id)
            except (KeyError, RuntimeError):
                continue
        for finalizer in list(self._finalizers.values()):
            finalizer.join(timeout=5)

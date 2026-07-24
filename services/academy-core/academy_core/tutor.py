from __future__ import annotations

import hashlib
import json
import re
import uuid
from typing import Any

from sqlalchemy import Engine, text

from .labs import LabConflict, LabNotFound, LabService
from .learning import now_utc, public_row
from .storage.runtime import RuntimeStore
from .transfers import TransferPreviewManager


POLICY_VERSION = "tutor-policy-1.0"
SAFE_PROVIDER = "local-safe-fallback"
SAFE_MODEL = "policy-diagnostic-v1"
HINT_LEVELS = {
    "knowledge_recall",
    "diagnostic_questions",
    "structured_decomposition",
}

_LEAK_PATTERNS = (
    re.compile(r"```"),
    re.compile(r"(?im)^\s*(?:diff --git|@@|\+\+\+|---)\b"),
    re.compile(r"(?i)\b(?:pip install|npm install|docker run|python\s+-[cm])\b"),
    re.compile(r"(?:把|将)第\s*\d+\s*行"),
    re.compile(r"(?:完整代码|完整实现|逐行修改|最终算法|伪代码如下)"),
    re.compile(
        r"1[.)、]\s+.+?2[.)、]\s+.+?3[.)、]\s+",
        re.DOTALL,
    ),
)


class TutorRejected(ValueError):
    pass


def validate_tutor_response(response: dict[str, Any]) -> None:
    required = {
        "response_type",
        "related_concepts",
        "questions",
        "material_refs",
        "next_user_action",
        "policy_summary",
    }
    if set(response) != required:
        raise TutorRejected("私教响应结构不符合政策。")
    if response["response_type"] not in HINT_LEVELS:
        raise TutorRejected("私教响应层级无效。")
    if not isinstance(response["questions"], list) or not 1 <= len(response["questions"]) <= 4:
        raise TutorRejected("私教问题数量无效。")
    if not isinstance(response["related_concepts"], list) or not isinstance(response["material_refs"], list):
        raise TutorRejected("私教引用结构无效。")
    flattened = json.dumps(response, ensure_ascii=False)
    if len(flattened) > 6000 or any(pattern.search(flattened) for pattern in _LEAK_PATTERNS):
        raise TutorRejected("私教响应可能包含实现或可执行指令。")
    for question in response["questions"]:
        if not isinstance(question, str) or not question.strip() or len(question) > 300:
            raise TutorRejected("私教问题内容无效。")


class TutorService:
    """M5 的本地安全降级私教。

    该服务仍强制执行不可变 preview、显式批准、一次性消费和泄漏检查。
    它不伪装成云 Provider，也不读取或存储任何 API Key。
    """

    def __init__(
        self,
        engine: Engine,
        labs: LabService,
        transfer_manager: TransferPreviewManager,
        store: RuntimeStore,
    ):
        self.engine = engine
        self.labs = labs
        self.transfer_manager = transfer_manager
        self.store = store

    def provider_settings(self) -> dict[str, Any]:
        return {
            "items": [
                {
                    "id": SAFE_PROVIDER,
                    "model": SAFE_MODEL,
                    "status": "available",
                    "network_required": False,
                    "credential_required": False,
                    "capabilities": ["lab_hint"],
                    "notice": "云端 Provider 未配置时使用固定规则生成的安全诊断问题。",
                }
            ]
        }

    def create_preview(
        self,
        *,
        workspace_id: str,
        test_run_id: str,
        expected: str,
        actual: str,
        attempted: str,
        error_hypothesis: str,
    ) -> dict[str, Any]:
        analysis = {
            "expected": expected.strip(),
            "actual": actual.strip(),
            "attempted": attempted.strip(),
            "error_hypothesis": error_hypothesis.strip(),
        }
        if any(len(value) < 3 for value in analysis.values()):
            raise TutorRejected("请求提示前，请填写预期、实际、已尝试内容和错误假设。")
        run = self.labs.test_run(test_run_id)
        if run["workspace_id"] != workspace_id:
            raise TutorRejected("测试运行不属于该工作区。")
        if run["status"] != "completed":
            raise TutorRejected("只有已完成的确定性测试才能生成提示上下文。")
        if run["score"] == run["max_score"]:
            raise TutorRejected("当前测试已全部通过，请先独立复盘或进入迁移题。")
        snapshot = self.labs.snapshot(run["snapshot_id"])
        snapshot_path = self.labs.snapshots_dir / snapshot["id"] / "solution.py"
        try:
            code = snapshot_path.read_bytes()
        except OSError as exc:
            raise LabNotFound("提示引用的快照不可用。") from exc
        public_cases = [
            case
            for case in self.labs.test_cases(test_run_id)
            if case["visibility"] == "public"
        ]
        metadata = {
            "schema_version": 1,
            "policy_version": POLICY_VERSION,
            "workspace_id": workspace_id,
            "snapshot_id": snapshot["id"],
            "snapshot_manifest_hash": snapshot["manifest_hash"],
            "test_run_id": test_run_id,
            "lab_definition_id": "cs106a-u2-grid-path",
            "objective_ids": ["state_update", "grid_coordinates"],
            "analysis": analysis,
            "public_test_summary": public_cases,
            "source_sha256": hashlib.sha256(code).hexdigest(),
            "excluded_categories": [
                "hidden_tests",
                "teacher_materials",
                "absolute_paths",
                "other_learning_history",
                "credentials",
            ],
        }
        preview = self.transfer_manager.create(
            purpose="tutor_hint",
            provider=SAFE_PROVIDER,
            model=SAFE_MODEL,
            items=[
                (
                    "tutor-context.json",
                    "L1_confirmed_send",
                    json.dumps(metadata, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                ),
                ("solution.py", "L1_confirmed_send", code),
            ],
        )
        preview["excluded_categories"] = metadata["excluded_categories"]
        return self.store.create_transfer_preview(preview)

    def request_hint(
        self,
        *,
        preview_id: str,
        manifest_hash: str,
        hint_level: str,
    ) -> dict[str, Any]:
        if hint_level not in HINT_LEVELS:
            raise TutorRejected("提示层级无效。")
        durable = self.store.get_transfer_preview(preview_id)
        private = self.transfer_manager.get_public(preview_id)
        if not durable or not private or durable.get("status") != "approved":
            raise TutorRejected("发送预览尚未批准、已过期或已消费。")
        if (
            durable.get("purpose") != "tutor_hint"
            or durable.get("provider") != SAFE_PROVIDER
            or durable.get("model") != SAFE_MODEL
            or durable.get("manifest_hash") != manifest_hash
        ):
            raise TutorRejected("发送预览与私教请求不一致。")
        try:
            contents = self.transfer_manager.inspect_approved(preview_id)
            metadata = json.loads(contents[0].decode("utf-8"))
        except (KeyError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._invalidate(preview_id)
            raise TutorRejected("发送预览内容不可用。") from exc
        workspace_id = str(metadata.get("workspace_id", ""))
        try:
            workspace_path = self.labs.resolve_workspace_path(workspace_id)
            current_code = (workspace_path / "solution.py").read_bytes()
        except (OSError, LabNotFound, LabConflict) as exc:
            self._invalidate(preview_id)
            raise TutorRejected("源工作区不可用，请重新生成发送预览。") from exc
        if hashlib.sha256(current_code).hexdigest() != metadata.get("source_sha256"):
            self._invalidate(preview_id)
            raise TutorRejected("源代码已变化，请重新生成并批准发送预览。")
        try:
            self.transfer_manager.consume(
                preview_id,
                provider=SAFE_PROVIDER,
                model=SAFE_MODEL,
                current_manifest_hash=manifest_hash,
            )
        except (KeyError, ValueError) as exc:
            self._invalidate(preview_id)
            raise TutorRejected("发送预览无法消费。") from exc
        consumed = self.transfer_manager.get_public(preview_id)
        if consumed:
            self.store.update_transfer_preview(preview_id, **consumed)
        self.transfer_manager.finalize(preview_id)

        response = self._safe_response(metadata, hint_level)
        validate_tutor_response(response)
        request_id = str(uuid.uuid4())
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO tutor_requests
                    (id, preview_id, test_run_id, provider, model, hint_level, status,
                     response_json, validation_status, created_at, finished_at)
                    VALUES (:id, :preview_id, :test_run_id, :provider, :model, :hint_level,
                            'completed', :response_json, 'safe_fallback', :now, :now)
                    """
                ),
                {
                    "id": request_id,
                    "preview_id": preview_id,
                    "test_run_id": metadata["test_run_id"],
                    "provider": SAFE_PROVIDER,
                    "model": SAFE_MODEL,
                    "hint_level": hint_level,
                    "response_json": json.dumps(
                        response,
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                    "now": now_utc(),
                },
            )
        return {
            "id": request_id,
            "status": "completed",
            "provider": SAFE_PROVIDER,
            "model": SAFE_MODEL,
            "validation_status": "safe_fallback",
            "response": response,
        }

    def get_request(self, request_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(
                text("SELECT * FROM tutor_requests WHERE id = :id"),
                {"id": request_id},
            ).first()
        if not row:
            raise TutorRejected("私教请求不存在。")
        value = public_row(row)
        value["response"] = json.loads(value.pop("response_json"))
        return value

    def _invalidate(self, preview_id: str) -> None:
        try:
            invalidated = self.transfer_manager.invalidate(preview_id)
        except (KeyError, ValueError):
            invalidated = self.transfer_manager.get_public(preview_id)
        if invalidated and self.store.get_transfer_preview(preview_id):
            self.store.update_transfer_preview(preview_id, **invalidated)
        self.transfer_manager.finalize(preview_id)

    @staticmethod
    def _safe_response(metadata: dict[str, Any], hint_level: str) -> dict[str, Any]:
        public_cases = metadata.get("public_test_summary", [])
        failed_count = sum(1 for case in public_cases if case.get("status") != "passed")
        questions = [
            "从原坐标到第一个返回坐标，行和列分别发生了什么变化？",
            "从第一个返回坐标到第二个返回坐标，哪一个维度应该保持不变？",
        ]
        if hint_level == "knowledge_recall":
            questions = ["在二维坐标中，向东和向南分别改变哪个维度？"]
        elif hint_level == "structured_decomposition":
            questions.append("请分别写出移动前、第一次移动后和第二次移动后的不变量。")
        return {
            "response_type": hint_level,
            "related_concepts": [
                {
                    "objective_id": "grid_coordinates",
                    "reason": f"公开测试中仍有 {failed_count} 个用例未通过，需要先核对坐标维度。",
                }
            ],
            "questions": questions,
            "material_refs": ["course://cs-local-starter/lab/cs106a-u2-grid-path"],
            "next_user_action": "先不用修改代码，逐个回答上述问题并记录每次移动后的坐标。",
            "policy_summary": "仅提供概念唤醒和诊断问题；未提供实现步骤、代码或隐藏测试信息。",
        }

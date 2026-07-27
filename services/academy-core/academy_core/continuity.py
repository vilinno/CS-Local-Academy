from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from sqlalchemy import Engine, text

from .learning import LearningService, now_utc, public_row


RECOVERY_CAUSES = {"schedule", "environment", "knowledge", "health", "unknown"}
RECOVERY_ACTIONS = {
    "resume_session",
    "review_first",
    "reduce_load",
    "fix_environment",
}
REPORT_TYPES = {"progress", "recovery"}


class ContinuityNotFound(ValueError):
    pass


class ContinuityConflict(ValueError):
    pass


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


class LearningContinuityService:
    """M6 的确定性恢复诊断、掌握摘要和本地报告。

    该服务不调用 AI，也不会直接把待办复制成“任务债务”。报告仅聚合本地
    结构化证据，不包含作答正文、笔记正文、代码、路径或隐藏测试信息。
    """

    def __init__(self, engine: Engine, learning: LearningService):
        self.engine = engine
        self.learning = learning

    def create_recovery_case(self) -> dict[str, Any]:
        with self.engine.begin() as connection:
            existing = connection.execute(
                text(
                    """
                    SELECT * FROM recovery_cases
                    WHERE status IN ('open', 'cause_recorded', 'diagnosed')
                    ORDER BY created_at DESC LIMIT 1
                    """
                )
            ).first()
            if existing:
                return self._public_case(existing)

            status = self.learning.recovery_status()
            if not status["required"]:
                raise ContinuityConflict("当前没有需要建立恢复案例的中断或暂停。")
            primary = status["primary_enrollment"]
            active_session = status["active_session"]
            case_id = str(uuid.uuid4())
            timestamp = now_utc()
            connection.execute(
                text(
                    """
                    INSERT INTO recovery_cases
                    (id, enrollment_id, session_id, status, created_at, updated_at)
                    VALUES (:id, :enrollment_id, :session_id, 'open', :now, :now)
                    """
                ),
                {
                    "id": case_id,
                    "enrollment_id": primary["id"] if primary else None,
                    "session_id": active_session["id"] if active_session else None,
                    "now": timestamp,
                },
            )
            row = connection.execute(
                text("SELECT * FROM recovery_cases WHERE id = :id"),
                {"id": case_id},
            ).one()
        return self._public_case(row)

    @staticmethod
    def _public_case(row: Any) -> dict[str, Any]:
        value = public_row(row)
        diagnostic = value.pop("diagnostic_json")
        value["diagnostic"] = json.loads(diagnostic) if diagnostic else None
        return value

    def recovery_case(self, case_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(
                text("SELECT * FROM recovery_cases WHERE id = :id"),
                {"id": case_id},
            ).first()
        if not row:
            raise ContinuityNotFound("恢复案例不存在。")
        return self._public_case(row)

    def record_cause(self, case_id: str, cause: str, note: str | None) -> dict[str, Any]:
        if cause not in RECOVERY_CAUSES:
            raise ContinuityConflict("中断原因无效。")
        safe_note = note.strip() if note else None
        if safe_note and len(safe_note) > 1000:
            raise ContinuityConflict("中断原因说明过长。")
        with self.engine.begin() as connection:
            row = connection.execute(
                text("SELECT status FROM recovery_cases WHERE id = :id"),
                {"id": case_id},
            ).first()
            if not row:
                raise ContinuityNotFound("恢复案例不存在。")
            if row.status not in {"open", "cause_recorded"}:
                raise ContinuityConflict("恢复案例当前不能修改中断原因。")
            connection.execute(
                text(
                    """
                    UPDATE recovery_cases
                    SET cause = :cause, cause_note = :note, status = 'cause_recorded',
                        diagnostic_json = NULL, updated_at = :now
                    WHERE id = :id
                    """
                ),
                {"id": case_id, "cause": cause, "note": safe_note, "now": now_utc()},
            )
        return self.recovery_case(case_id)

    def diagnose(self, case_id: str) -> dict[str, Any]:
        with self.engine.begin() as connection:
            row = connection.execute(
                text("SELECT * FROM recovery_cases WHERE id = :id"),
                {"id": case_id},
            ).first()
            if not row:
                raise ContinuityNotFound("恢复案例不存在。")
            if row.status not in {"cause_recorded", "diagnosed"} or not row.cause:
                raise ContinuityConflict("请先记录中断原因。")

            action_map = {
                "schedule": ["reduce_load", "review_first", "resume_session"],
                "environment": ["fix_environment", "review_first"],
                "knowledge": ["review_first", "resume_session"],
                "health": ["reduce_load", "review_first"],
                "unknown": ["review_first", "reduce_load"],
            }
            status = self.learning.recovery_status()
            actions = action_map[row.cause]
            if not status["active_session"]:
                actions = [action for action in actions if action != "resume_session"]
            diagnostic = {
                "schema_version": 1,
                "cause": row.cause,
                "signals": {
                    "interrupted_session": bool(status["active_session"]),
                    "primary_paused": bool(
                        status["primary_enrollment"]
                        and status["primary_enrollment"]["status"] == "paused"
                    ),
                    "due_review_count": status["due_review_count"],
                },
                "recommended_actions": actions,
                "task_debt_created": False,
                "explanation": "先恢复上下文或降低负荷；不把缺课天数机械复制成新任务。",
            }
            connection.execute(
                text(
                    """
                    UPDATE recovery_cases
                    SET status = 'diagnosed', diagnostic_json = :diagnostic, updated_at = :now
                    WHERE id = :id
                    """
                ),
                {
                    "id": case_id,
                    "diagnostic": _canonical_json(diagnostic),
                    "now": now_utc(),
                },
            )
        return self.recovery_case(case_id)

    def apply(self, case_id: str, action: str) -> dict[str, Any]:
        if action not in RECOVERY_ACTIONS:
            raise ContinuityConflict("恢复动作无效。")
        with self.engine.begin() as connection:
            row = connection.execute(
                text("SELECT * FROM recovery_cases WHERE id = :id"),
                {"id": case_id},
            ).first()
            if not row:
                raise ContinuityNotFound("恢复案例不存在。")
            if row.status != "diagnosed" or not row.diagnostic_json:
                raise ContinuityConflict("恢复案例尚未完成诊断。")
            diagnostic = json.loads(row.diagnostic_json)
            if action not in diagnostic["recommended_actions"]:
                raise ContinuityConflict("所选动作不在本次诊断允许范围内。")
            if action == "resume_session":
                session = connection.execute(
                    text(
                        "SELECT status FROM learning_sessions WHERE id = :id"
                    ),
                    {"id": row.session_id},
                ).first()
                if not session or session.status != "active":
                    raise ContinuityConflict("原学习会话已不可恢复。")
            timestamp = now_utc()
            connection.execute(
                text(
                    """
                    UPDATE recovery_cases
                    SET status = 'applied', applied_action = :action,
                        applied_at = :now, updated_at = :now
                    WHERE id = :id
                    """
                ),
                {"id": case_id, "action": action, "now": timestamp},
            )
        return self.recovery_case(case_id)

    def mastery(self) -> dict[str, Any]:
        with self.engine.connect() as connection:
            by_type = connection.execute(
                text(
                    """
                    SELECT evidence_type, COUNT(*) AS evidence_count,
                           MAX(created_at) AS latest_at
                    FROM mastery_evidence
                    GROUP BY evidence_type
                    ORDER BY evidence_type
                    """
                )
            ).all()
            task_counts = connection.execute(
                text(
                    """
                    SELECT status, COUNT(*) AS task_count
                    FROM learning_tasks GROUP BY status ORDER BY status
                    """
                )
            ).all()
        return {
            "evidence": [public_row(row) for row in by_type],
            "tasks": [public_row(row) for row in task_counts],
            "derived_only": True,
            "explanation": "掌握摘要由追加式证据派生；AI 不是唯一判定者。",
        }

    def generate_report(
        self,
        report_type: str,
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        if report_type not in REPORT_TYPES:
            raise ContinuityConflict("报告类型无效。")
        request_payload = {"report_type": report_type, "schema_version": 1}
        request_hash = _hash(request_payload)
        with self.engine.begin() as connection:
            if idempotency_key:
                existing = connection.execute(
                    text(
                        "SELECT * FROM learning_reports WHERE idempotency_key = :key"
                    ),
                    {"key": idempotency_key},
                ).first()
                if existing:
                    if existing.request_hash != request_hash:
                        raise ContinuityConflict("幂等键已用于不同的报告请求。")
                    return self._public_report(existing)

            snapshot = self._report_snapshot(connection, report_type)
            markdown = self._render_markdown(snapshot)
            report_id = str(uuid.uuid4())
            connection.execute(
                text(
                    """
                    INSERT INTO learning_reports
                    (id, report_type, request_hash, idempotency_key, snapshot_hash,
                     content_json, markdown, created_at)
                    VALUES (:id, :report_type, :request_hash, :idempotency_key,
                            :snapshot_hash, :content_json, :markdown, :created_at)
                    """
                ),
                {
                    "id": report_id,
                    "report_type": report_type,
                    "request_hash": request_hash,
                    "idempotency_key": idempotency_key,
                    "snapshot_hash": _hash(snapshot),
                    "content_json": _canonical_json(snapshot),
                    "markdown": markdown,
                    "created_at": now_utc(),
                },
            )
            row = connection.execute(
                text("SELECT * FROM learning_reports WHERE id = :id"),
                {"id": report_id},
            ).one()
        return self._public_report(row)

    def _report_snapshot(self, connection: Any, report_type: str) -> dict[str, Any]:
        scalar_queries = {
            "completed_sessions": (
                "SELECT COUNT(*) FROM learning_sessions WHERE status = 'completed'"
            ),
            "completed_tasks": (
                "SELECT COUNT(*) FROM learning_tasks WHERE status = 'completed'"
            ),
            "pending_tasks": "SELECT COUNT(*) FROM learning_tasks WHERE status = 'pending'",
            "completed_reviews": (
                "SELECT COUNT(*) FROM review_tasks WHERE status = 'completed'"
            ),
            "pending_reviews": (
                "SELECT COUNT(*) FROM review_tasks WHERE status = 'pending'"
            ),
            "mastery_evidence": "SELECT COUNT(*) FROM mastery_evidence",
            "completed_lab_runs": (
                "SELECT COUNT(*) FROM test_runs WHERE status = 'completed'"
            ),
        }
        metrics = {
            key: int(connection.execute(text(query)).scalar_one())
            for key, query in scalar_queries.items()
        }
        latest_recovery = connection.execute(
            text(
                """
                SELECT status, cause, applied_action, created_at, applied_at
                FROM recovery_cases ORDER BY created_at DESC LIMIT 1
                """
            )
        ).first()
        return {
            "schema_version": 1,
            "report_type": report_type,
            "generated_at": now_utc().isoformat(),
            "metrics": metrics,
            "latest_recovery": public_row(latest_recovery) if latest_recovery else None,
            "privacy": {
                "contains_answer_text": False,
                "contains_note_text": False,
                "contains_code": False,
                "contains_paths": False,
                "contains_hidden_tests": False,
            },
        }

    @staticmethod
    def _render_markdown(snapshot: dict[str, Any]) -> str:
        metrics = snapshot["metrics"]
        recovery = snapshot["latest_recovery"]
        recovery_line = (
            f"- 最近恢复案例：{recovery['status']} / {recovery.get('cause') or '未记录原因'}"
            if recovery
            else "- 最近恢复案例：无"
        )
        return "\n".join(
            [
                "# CS Academy Local 学习报告",
                "",
                f"- 生成时间：{snapshot['generated_at']}",
                f"- 已完成学习会话：{metrics['completed_sessions']}",
                f"- 已完成任务：{metrics['completed_tasks']}",
                f"- 待完成任务：{metrics['pending_tasks']}",
                f"- 已完成延迟复测：{metrics['completed_reviews']}",
                f"- 待完成复测：{metrics['pending_reviews']}",
                f"- 掌握证据数：{metrics['mastery_evidence']}",
                f"- 已完成实验运行：{metrics['completed_lab_runs']}",
                recovery_line,
                "",
                "本报告只包含本地聚合计数，不包含作答、笔记、代码、路径或隐藏测试正文。",
                "",
            ]
        )

    @staticmethod
    def _public_report(row: Any) -> dict[str, Any]:
        value = public_row(row)
        return {
            "id": value["id"],
            "report_type": value["report_type"],
            "snapshot_hash": value["snapshot_hash"],
            "content": json.loads(value["content_json"]),
            "created_at": value["created_at"],
            "markdown_path": f"/api/v1/reports/{value['id']}/markdown",
        }

    def report(self, report_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(
                text("SELECT * FROM learning_reports WHERE id = :id"),
                {"id": report_id},
            ).first()
        if not row:
            raise ContinuityNotFound("学习报告不存在。")
        return self._public_report(row)

    def report_markdown(self, report_id: str) -> str:
        with self.engine.connect() as connection:
            markdown = connection.execute(
                text("SELECT markdown FROM learning_reports WHERE id = :id"),
                {"id": report_id},
            ).scalar_one_or_none()
        if markdown is None:
            raise ContinuityNotFound("学习报告不存在。")
        return str(markdown)

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def public_row(row: Any) -> dict[str, Any]:
    value = dict(row._mapping)
    for key, item in tuple(value.items()):
        if isinstance(item, datetime):
            normalized = item if item.tzinfo else item.replace(tzinfo=timezone.utc)
            value[key] = normalized.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return value


class LearningConflict(ValueError):
    pass


class LearningNotFound(ValueError):
    pass


class LearningService:
    """由教学核心独占写入的 M1—M3 最小学习闭环。"""

    STARTER_COURSE_ID = "cs-local-starter"

    def __init__(self, engine: Engine):
        self.engine = engine
        self._seed_starter_course()

    def _seed_starter_course(self) -> None:
        created_at = now_utc()
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT OR IGNORE INTO courses (id, title, summary, source_kind, created_at)
                    VALUES (:id, :title, :summary, 'built_in_metadata', :created_at)
                    """
                ),
                {
                    "id": self.STARTER_COURSE_ID,
                    "title": "CS 学习闭环试学",
                    "summary": "不含第三方教材正文的本地试学课程，用于验证学习、练习、复盘和恢复。",
                    "created_at": created_at,
                },
            )
            tasks = (
                ("starter-teach", "lesson", "建立可验证的学习目标", "先明确今天要形成的能力证据。", 12, 10),
                ("starter-practice", "practice", "写下假设与一个反例", "用独立练习检查是否真正理解。", 15, 20),
                ("starter-reflect", "reflection", "完成一次学习复盘", "记录有效策略与下一次要验证的问题。", 8, 30),
                ("starter-lab", "lab", "完成 U2 网格路径实验", "用不可变快照和公开/隐藏测试形成代码证据。", 20, 40),
            )
            for task_id, kind, title, reason, minutes, order in tasks:
                connection.execute(
                    text(
                        """
                        INSERT OR IGNORE INTO learning_tasks
                        (id, course_id, kind, title, reason, estimated_minutes, status, sort_order)
                        VALUES (:id, :course_id, :kind, :title, :reason, :minutes, 'pending', :sort_order)
                        """
                    ),
                    {
                        "id": task_id,
                        "course_id": self.STARTER_COURSE_ID,
                        "kind": kind,
                        "title": title,
                        "reason": reason,
                        "minutes": minutes,
                        "sort_order": order,
                    },
                )

    def profile(self) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(text("SELECT * FROM user_profile WHERE id = 1")).first()
        if not row:
            return {"timezone": "Asia/Shanghai", "locale": "zh-CN", "configured": False}
        value = public_row(row)
        value["configured"] = True
        return value

    def update_profile(self, timezone_name: str, locale: str) -> dict[str, Any]:
        timestamp = now_utc()
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO user_profile (id, timezone, locale, created_at, updated_at)
                    VALUES (1, :timezone, :locale, :now, :now)
                    ON CONFLICT(id) DO UPDATE SET
                      timezone = excluded.timezone,
                      locale = excluded.locale,
                      updated_at = excluded.updated_at
                    """
                ),
                {"timezone": timezone_name, "locale": locale, "now": timestamp},
            )
        return self.profile()

    def courses(self) -> list[dict[str, Any]]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                text(
                    """
                    SELECT c.*, e.id AS enrollment_id, e.role, e.status AS enrollment_status, e.version
                    FROM courses c
                    LEFT JOIN enrollments e ON e.course_id = c.id
                        AND e.status IN ('trial', 'active', 'paused')
                    ORDER BY c.created_at, c.id
                    """
                )
            ).all()
        return [public_row(row) for row in rows]

    def enroll(self, course_id: str, role: str) -> dict[str, Any]:
        if role not in {"primary", "exploration"}:
            raise LearningConflict("课程角色无效。")
        timestamp = now_utc()
        enrollment_id = str(uuid.uuid4())
        try:
            with self.engine.begin() as connection:
                course = connection.execute(
                    text(
                        """
                        SELECT c.id, c.source_kind, p.package_version, p.lifecycle_status,
                               p.content_hash, p.lock_hash, p.validation_report_json
                        FROM courses c
                        LEFT JOIN course_packages p ON p.id = c.id
                        WHERE c.id = :course_id
                        """
                    ),
                    {"course_id": course_id},
                ).first()
                if not course:
                    raise LearningNotFound("课程不存在。")
                package_values: dict[str, Any] = {
                    "package_version": None,
                    "content_hash": None,
                    "lock_hash": None,
                    "grader_version": None,
                    "environment_digests_json": None,
                }
                if course.source_kind == "course_package":
                    if course.lifecycle_status not in {"Executable", "Active"}:
                        raise LearningConflict("课程包尚未获得执行授权。")
                    report = json.loads(course.validation_report_json)
                    package_values = {
                        "package_version": course.package_version,
                        "content_hash": course.content_hash,
                        "lock_hash": course.lock_hash,
                        "grader_version": report.get("grader_version"),
                        "environment_digests_json": json.dumps(
                            report.get("environment_digests", []),
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                    }
                connection.execute(
                    text(
                        """
                        INSERT INTO enrollments
                        (id, course_id, role, status, version, started_at, updated_at,
                         package_version, content_hash, lock_hash, grader_version,
                         environment_digests_json)
                        VALUES (:id, :course_id, :role, 'trial', 1, :now, :now,
                                :package_version, :content_hash, :lock_hash, :grader_version,
                                :environment_digests_json)
                        """
                    ),
                    {
                        "id": enrollment_id,
                        "course_id": course_id,
                        "role": role,
                        "now": timestamp,
                        **package_values,
                    },
                )
        except IntegrityError as exc:
            raise LearningConflict(
                "该课程名额已占用；暂停主线不会释放主线名额。"
            ) from exc
        return self.enrollment(enrollment_id)

    def enrollment(self, enrollment_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(
                text("SELECT * FROM enrollments WHERE id = :id"),
                {"id": enrollment_id},
            ).first()
        if not row:
            raise LearningNotFound("选课记录不存在。")
        return public_row(row)

    def update_enrollment(self, enrollment_id: str, action: str, expected_version: int) -> dict[str, Any]:
        transitions = {
            "activate": ("trial", "active"),
            "abandon_trial": ("trial", "trial_abandoned"),
            "pause": ("active", "paused"),
            "resume": ("paused", "active"),
            "complete": ("active", "completed"),
            "withdraw": ("active", "withdrawn"),
        }
        if action not in transitions:
            raise LearningConflict("选课动作无效。")
        current, target = transitions[action]
        timestamp = now_utc()
        ended_at = timestamp if target in {"completed", "withdrawn"} else None
        with self.engine.begin() as connection:
            enrollment = connection.execute(
                text("SELECT course_id FROM enrollments WHERE id = :id"),
                {"id": enrollment_id},
            ).first()
            if not enrollment:
                raise LearningNotFound("选课记录不存在。")
            result = connection.execute(
                text(
                    """
                    UPDATE enrollments
                    SET status = :target, version = version + 1, updated_at = :now, ended_at = :ended_at
                    WHERE id = :id AND status = :current AND version = :expected_version
                    """
                ),
                {
                    "id": enrollment_id,
                    "current": current,
                    "target": target,
                    "expected_version": expected_version,
                    "now": timestamp,
                    "ended_at": ended_at,
                },
            )
            if result.rowcount != 1:
                raise LearningConflict("课程状态已变化，请刷新后重试。")
            if action == "activate":
                connection.execute(
                    text(
                        """
                        UPDATE course_packages
                        SET lifecycle_status = 'Active', updated_at = :now
                        WHERE id = :course_id AND lifecycle_status = 'Executable'
                        """
                    ),
                    {"course_id": enrollment.course_id, "now": timestamp},
                )
        return self.enrollment(enrollment_id)

    def today(self) -> dict[str, Any]:
        with self.engine.connect() as connection:
            enrollment = connection.execute(
                text(
                    """
                    SELECT * FROM enrollments
                    WHERE role = 'primary' AND status IN ('active', 'paused')
                    ORDER BY started_at LIMIT 1
                    """
                )
            ).first()
            active_session = connection.execute(
                text(
                    """
                    SELECT s.*, t.title AS task_title
                    FROM learning_sessions s
                    JOIN learning_tasks t ON t.id = s.task_id
                    WHERE s.status = 'active'
                    ORDER BY s.updated_at DESC LIMIT 1
                    """
                )
            ).first()
            task = None
            if enrollment and enrollment.status == "active":
                task = connection.execute(
                    text(
                        """
                        SELECT * FROM learning_tasks
                        WHERE course_id = :course_id AND status = 'pending'
                        ORDER BY sort_order LIMIT 1
                        """
                    ),
                    {"course_id": enrollment.course_id},
                ).first()
            review_count = int(
                connection.execute(
                    text("SELECT COUNT(*) FROM review_tasks WHERE status = 'pending' AND due_at <= :now"),
                    {"now": now_utc()},
                ).scalar_one()
            )
        mode = "recovery" if active_session else "normal"
        if enrollment and enrollment.status == "paused":
            mode = "recovery"
        return {
            "mode": mode,
            "enrollment": public_row(enrollment) if enrollment else None,
            "active_session": public_row(active_session) if active_session else None,
            "next_task": public_row(task) if task else None,
            "review_count": review_count,
            "estimated_minutes": int(task.estimated_minutes) if task else 0,
            "reason": (
                "检测到未完成会话，先恢复到上次阶段。"
                if active_session
                else "按课程顺序推进下一项可验证任务。"
                if task
                else "请先在课程页选择一门主线课程。"
            ),
        }

    def recovery_status(self) -> dict[str, Any]:
        with self.engine.connect() as connection:
            active_session = connection.execute(
                text(
                    """
                    SELECT s.id, s.task_id, s.current_stage, s.updated_at, t.title AS task_title
                    FROM learning_sessions s
                    JOIN learning_tasks t ON t.id = s.task_id
                    WHERE s.status = 'active'
                    ORDER BY s.updated_at DESC LIMIT 1
                    """
                )
            ).first()
            primary = connection.execute(
                text(
                    """
                    SELECT id, status, course_id, updated_at
                    FROM enrollments
                    WHERE role = 'primary' AND status IN ('trial', 'active', 'paused')
                    ORDER BY updated_at DESC LIMIT 1
                    """
                )
            ).first()
            due_reviews = int(
                connection.execute(
                    text(
                        "SELECT COUNT(*) FROM review_tasks "
                        "WHERE status = 'pending' AND due_at <= :now"
                    ),
                    {"now": now_utc()},
                ).scalar_one()
            )
            pending_tasks = int(
                connection.execute(
                    text("SELECT COUNT(*) FROM learning_tasks WHERE status = 'pending'")
                ).scalar_one()
            )

        causes: list[str] = []
        next_action = "continue_today_plan"
        required = False
        if active_session:
            required = True
            causes.append("interrupted_session")
            next_action = "resume_interrupted_session"
        if primary and primary.status == "paused":
            required = True
            causes.append("primary_paused")
            next_action = "record_interruption_cause_before_replan"
        if due_reviews:
            causes.append("delayed_review_due")
            if not required:
                next_action = "complete_due_review_before_new_content"
        return {
            "required": required,
            "causes": causes,
            "next_action": next_action,
            "active_session": public_row(active_session) if active_session else None,
            "primary_enrollment": public_row(primary) if primary else None,
            "due_review_count": due_reviews,
            "pending_task_count": pending_tasks,
            "task_debt_created": False,
            "explanation": (
                "检测到中断或暂停；先恢复上下文并记录原因，再决定是否重排。"
                if required
                else "没有需要单独处理的中断；按今日计划继续。"
            ),
        }

    def start_or_resume_session(self, task_id: str) -> tuple[dict[str, Any], bool]:
        with self.engine.begin() as connection:
            existing = connection.execute(
                text("SELECT * FROM learning_sessions WHERE task_id = :task_id AND status = 'active'"),
                {"task_id": task_id},
            ).first()
            if existing:
                return public_row(existing), True
            task = connection.execute(
                text("SELECT * FROM learning_tasks WHERE id = :id AND status = 'pending'"),
                {"id": task_id},
            ).first()
            if not task:
                raise LearningConflict("任务不存在或已完成。")
            session_id = str(uuid.uuid4())
            timestamp = now_utc()
            connection.execute(
                text(
                    """
                    INSERT INTO learning_sessions
                    (id, task_id, status, current_stage, resume_json, started_at, updated_at)
                    VALUES (:id, :task_id, 'active', 'teaching', '{}', :now, :now)
                    """
                ),
                {"id": session_id, "task_id": task_id, "now": timestamp},
            )
            row = connection.execute(
                text("SELECT * FROM learning_sessions WHERE id = :id"),
                {"id": session_id},
            ).one()
        return public_row(row), False

    def session(self, session_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(
                text(
                    """
                    SELECT s.*, t.title AS task_title, t.kind AS task_kind, t.reason AS task_reason
                    FROM learning_sessions s JOIN learning_tasks t ON t.id = s.task_id
                    WHERE s.id = :id
                    """
                ),
                {"id": session_id},
            ).first()
        if not row:
            raise LearningNotFound("学习会话不存在。")
        value = public_row(row)
        value["resume"] = json.loads(value.pop("resume_json"))
        return value

    def save_session(self, session_id: str, stage: str, resume: dict[str, Any]) -> dict[str, Any]:
        if stage not in {"teaching", "practice", "reflection"}:
            raise LearningConflict("学习阶段无效。")
        with self.engine.begin() as connection:
            result = connection.execute(
                text(
                    """
                    UPDATE learning_sessions
                    SET current_stage = :stage, resume_json = :resume, updated_at = :now
                    WHERE id = :id AND status = 'active'
                    """
                ),
                {
                    "id": session_id,
                    "stage": stage,
                    "resume": json.dumps(resume, ensure_ascii=False, sort_keys=True),
                    "now": now_utc(),
                },
            )
            if result.rowcount != 1:
                raise LearningConflict("会话已结束，不能继续写入。")
        return self.session(session_id)

    def complete_session(self, session_id: str, reflection: str) -> dict[str, Any]:
        if len(reflection.strip()) < 3:
            raise LearningConflict("请先写下至少一句自己的复盘。")
        timestamp = now_utc()
        with self.engine.begin() as connection:
            session = connection.execute(
                text("SELECT * FROM learning_sessions WHERE id = :id"),
                {"id": session_id},
            ).first()
            if not session:
                raise LearningNotFound("学习会话不存在。")
            if session.status == "completed":
                return self.session(session_id)
            if session.status != "active":
                raise LearningConflict("会话当前不能完成。")
            connection.execute(
                text(
                    """
                    UPDATE learning_sessions
                    SET status = 'completed', current_stage = 'reflection',
                        resume_json = :resume, updated_at = :now, completed_at = :now
                    WHERE id = :id
                    """
                ),
                {
                    "id": session_id,
                    "resume": json.dumps({"reflection": reflection}, ensure_ascii=False),
                    "now": timestamp,
                },
            )
            connection.execute(
                text("UPDATE learning_tasks SET status = 'completed', completed_at = :now WHERE id = :id"),
                {"id": session.task_id, "now": timestamp},
            )
            task = connection.execute(
                text("SELECT course_id FROM learning_tasks WHERE id = :id"),
                {"id": session.task_id},
            ).one()
            connection.execute(
                text(
                    """
                    INSERT INTO mastery_evidence
                    (id, course_id, task_id, evidence_type, payload_json, created_at)
                    VALUES (:id, :course_id, :task_id, 'self_reflection', :payload, :now)
                    """
                ),
                {
                    "id": str(uuid.uuid4()),
                    "course_id": task.course_id,
                    "task_id": session.task_id,
                    "payload": json.dumps({"reflection": reflection}, ensure_ascii=False),
                    "now": timestamp,
                },
            )
            connection.execute(
                text(
                    """
                    INSERT OR IGNORE INTO review_tasks
                    (id, course_id, prompt, status, due_at)
                    VALUES (:id, :course_id, :prompt, 'pending', :due_at)
                    """
                ),
                {
                    "id": f"review-{session.task_id}",
                    "course_id": task.course_id,
                    "prompt": "不用查看笔记，说明本次任务的目标与一个可验证例子。",
                    "due_at": timestamp,
                },
            )
        return self.session(session_id)

    def add_note(self, body: str, session_id: str | None = None) -> dict[str, Any]:
        if not body.strip():
            raise LearningConflict("记录内容不能为空。")
        note_id = str(uuid.uuid4())
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO quick_notes (id, session_id, body, created_at)
                    VALUES (:id, :session_id, :body, :now)
                    """
                ),
                {"id": note_id, "session_id": session_id, "body": body.strip(), "now": now_utc()},
            )
            row = connection.execute(
                text("SELECT * FROM quick_notes WHERE id = :id"),
                {"id": note_id},
            ).one()
        return public_row(row)

    def notes(self) -> list[dict[str, Any]]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                text("SELECT * FROM quick_notes ORDER BY created_at DESC LIMIT 100")
            ).all()
        return [public_row(row) for row in rows]

    def reviews(self) -> list[dict[str, Any]]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                text("SELECT * FROM review_tasks ORDER BY due_at, id")
            ).all()
        return [public_row(row) for row in rows]

    def complete_review(self, review_id: str, answer: str) -> dict[str, Any]:
        if len(answer.strip()) < 3:
            raise LearningConflict("请先提交自己的复测回答。")
        timestamp = now_utc()
        with self.engine.begin() as connection:
            review = connection.execute(
                text("SELECT * FROM review_tasks WHERE id = :id"),
                {"id": review_id},
            ).first()
            if not review:
                raise LearningNotFound("复习任务不存在。")
            if review.status != "completed":
                connection.execute(
                    text(
                        "UPDATE review_tasks SET status = 'completed', completed_at = :now WHERE id = :id"
                    ),
                    {"id": review_id, "now": timestamp},
                )
                connection.execute(
                    text(
                        """
                        INSERT INTO mastery_evidence
                        (id, course_id, task_id, evidence_type, payload_json, created_at)
                        VALUES (:id, :course_id, NULL, 'delayed_retest', :payload, :now)
                        """
                    ),
                    {
                        "id": str(uuid.uuid4()),
                        "course_id": review.course_id,
                        "payload": json.dumps({"answer": answer}, ensure_ascii=False),
                        "now": timestamp,
                    },
                )
            row = connection.execute(
                text("SELECT * FROM review_tasks WHERE id = :id"),
                {"id": review_id},
            ).one()
        return public_row(row)

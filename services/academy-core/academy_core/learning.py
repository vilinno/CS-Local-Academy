from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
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

    @staticmethod
    def _lesson_for_task(connection: Any, task_id: str) -> Any | None:
        return connection.execute(
            text(
                """
                SELECT l.*
                FROM learning_tasks t
                JOIN course_lessons l ON l.id = t.target_definition_id
                WHERE t.id = :task_id AND t.kind = 'lesson'
                """
            ),
            {"task_id": task_id},
        ).first()

    @staticmethod
    def _latest_attempts(connection: Any, session_id: str) -> dict[str, dict[str, Any]]:
        rows = connection.execute(
            text(
                """
                SELECT * FROM assessment_attempts
                WHERE session_id = :session_id
                ORDER BY created_at, id
                """
            ),
            {"session_id": session_id},
        ).all()
        return {
            row.assessment_item_id: public_row(row)
            for row in rows
        }

    @staticmethod
    def _stage_submissions(connection: Any, session_id: str) -> dict[str, dict[str, Any]]:
        rows = connection.execute(
            text(
                """
                SELECT * FROM session_stage_submissions
                WHERE session_id = :session_id
                ORDER BY created_at, id
                """
            ),
            {"session_id": session_id},
        ).all()
        return {row.stage_key: public_row(row) for row in rows}

    @staticmethod
    def _public_assessment_definition(value: dict[str, Any]) -> dict[str, Any]:
        public: dict[str, Any] = {}
        options = value.get("options")
        if isinstance(options, list):
            public["options"] = [
                {
                    "id": str(option["id"]),
                    "label": str(option["label"]),
                }
                for option in options
                if isinstance(option, dict)
                and option.get("id") is not None
                and option.get("label") is not None
            ]
        minimum = value.get("minimum_characters")
        if isinstance(minimum, int):
            public["minimum_characters"] = minimum
        return public

    def _delivery_for_session(
        self,
        connection: Any,
        session_row: Any,
        lesson_row: Any,
    ) -> dict[str, Any]:
        stages = json.loads(lesson_row.stages_json)
        submissions = self._stage_submissions(connection, session_row.id)
        latest_attempts = self._latest_attempts(connection, session_row.id)
        current_stage = next(
            (stage for stage in stages if stage["key"] == session_row.current_stage),
            None,
        )
        if current_stage is None:
            raise LearningConflict("课程包课时阶段与会话状态不一致。")
        resources: list[dict[str, Any]] = []
        for resource_id in current_stage.get("resource_ids", []):
            row = connection.execute(
                text(
                    """
                    SELECT id, resource_key, resource_type, title, content_text, external_url,
                           definition_hash
                    FROM course_resources WHERE id = :id
                    """
                ),
                {"id": resource_id},
            ).first()
            if row:
                resources.append(public_row(row))

        assessment_group: dict[str, Any] | None = None
        group_id = current_stage.get("assessment_group_id")
        if group_id:
            group = connection.execute(
                text("SELECT * FROM course_assessment_groups WHERE id = :id"),
                {"id": group_id},
            ).first()
            if not group:
                raise LearningConflict("课程包练习组索引缺失。")
            item_rows = connection.execute(
                text(
                    """
                    SELECT i.*
                    FROM course_assessment_group_items gi
                    JOIN course_assessment_items i ON i.id = gi.item_id
                    WHERE gi.group_id = :group_id
                    ORDER BY gi.sort_order, i.id
                    """
                ),
                {"group_id": group_id},
            ).all()
            items: list[dict[str, Any]] = []
            for item_row in item_rows:
                definition = self._public_assessment_definition(
                    json.loads(item_row.definition_json)
                )
                attempt = latest_attempts.get(item_row.id)
                items.append(
                    {
                        "id": item_row.id,
                        "item_key": item_row.item_key,
                        "type": item_row.item_type,
                        "prompt": item_row.prompt,
                        "config": definition,
                        "latest_outcome": attempt["outcome"] if attempt else None,
                        "latest_feedback": (
                            json.loads(attempt["feedback_json"]) if attempt else None
                        ),
                    }
                )
            assessment_group = {
                "id": group.id,
                "title": group.title,
                "required": bool(group.required),
                "items": items,
            }

        stage_views = []
        for stage in stages:
            key = stage["key"]
            if key in submissions:
                status = "completed"
            elif key == session_row.current_stage:
                status = "current"
            else:
                status = "locked"
            stage_views.append(
                {
                    "key": key,
                    "estimated_minutes": int(stage.get("estimated_minutes", 0)),
                    "status": status,
                }
            )
        current_index = next(
            index for index, stage in enumerate(stages) if stage["key"] == session_row.current_stage
        )
        return {
            "lesson_id": lesson_row.id,
            "lesson_key": lesson_row.lesson_key,
            "title": lesson_row.title,
            "definition_hash": lesson_row.definition_hash,
            "stages": stage_views,
            "current": {
                "key": current_stage["key"],
                "estimated_minutes": int(current_stage.get("estimated_minutes", 0)),
                "resources": resources,
                "assessment_group": assessment_group,
                "lab_definition_id": current_stage.get("lab_definition_id"),
                "is_final": current_index == len(stages) - 1,
            },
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
            lesson = self._lesson_for_task(connection, task_id)
            initial_stage = "teaching"
            if lesson:
                stages = json.loads(lesson.stages_json)
                if not stages:
                    raise LearningConflict("课程课时没有可执行阶段。")
                initial_stage = str(stages[0]["key"])
            session_id = str(uuid.uuid4())
            timestamp = now_utc()
            connection.execute(
                text(
                    """
                    INSERT INTO learning_sessions
                    (id, task_id, status, current_stage, resume_json, started_at, updated_at)
                    VALUES (:id, :task_id, 'active', :initial_stage, '{}', :now, :now)
                    """
                ),
                {
                    "id": session_id,
                    "task_id": task_id,
                    "initial_stage": initial_stage,
                    "now": timestamp,
                },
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
                    SELECT s.*, t.title AS task_title, t.kind AS task_kind,
                           t.reason AS task_reason, t.target_definition_id
                    FROM learning_sessions s JOIN learning_tasks t ON t.id = s.task_id
                    WHERE s.id = :id
                    """
                ),
                {"id": session_id},
            ).first()
            lesson = self._lesson_for_task(connection, row.task_id) if row else None
            delivery = self._delivery_for_session(connection, row, lesson) if lesson else None
        if not row:
            raise LearningNotFound("学习会话不存在。")
        value = public_row(row)
        value["resume"] = json.loads(value.pop("resume_json"))
        value["delivery"] = delivery
        return value

    def save_session(self, session_id: str, stage: str, resume: dict[str, Any]) -> dict[str, Any]:
        with self.engine.begin() as connection:
            session = connection.execute(
                text("SELECT * FROM learning_sessions WHERE id = :id"),
                {"id": session_id},
            ).first()
            if not session or session.status != "active":
                raise LearningConflict("会话已结束，不能继续写入。")
            lesson = self._lesson_for_task(connection, session.task_id)
            if lesson:
                valid_stages = {item["key"] for item in json.loads(lesson.stages_json)}
                if stage not in valid_stages or stage != session.current_stage:
                    raise LearningConflict("只能保存当前课程阶段。")
            elif stage not in {"teaching", "practice", "reflection"}:
                raise LearningConflict("学习阶段无效。")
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

    def submit_assessment(
        self,
        session_id: str,
        assessment_item_id: str,
        answer: Any,
    ) -> dict[str, Any]:
        answer_json = json.dumps(answer, ensure_ascii=False, sort_keys=True)
        if len(answer_json.encode("utf-8")) > 8 * 1024:
            raise LearningConflict("单次练习作答超过大小限制。")
        with self.engine.begin() as connection:
            session = connection.execute(
                text("SELECT * FROM learning_sessions WHERE id = :id"),
                {"id": session_id},
            ).first()
            if not session or session.status != "active":
                raise LearningConflict("学习会话当前不能提交练习。")
            lesson = self._lesson_for_task(connection, session.task_id)
            if not lesson:
                raise LearningConflict("该会话没有课程包练习。")
            stages = json.loads(lesson.stages_json)
            stage = next(
                (item for item in stages if item["key"] == session.current_stage),
                None,
            )
            if not stage or not stage.get("assessment_group_id"):
                raise LearningConflict("当前阶段不是可作答练习。")
            item = connection.execute(
                text(
                    """
                    SELECT i.*
                    FROM course_assessment_group_items gi
                    JOIN course_assessment_items i ON i.id = gi.item_id
                    WHERE gi.group_id = :group_id AND i.id = :item_id
                    """
                ),
                {
                    "group_id": stage["assessment_group_id"],
                    "item_id": assessment_item_id,
                },
            ).first()
            if not item:
                raise LearningConflict("练习题不属于当前阶段。")
            definition = json.loads(item.definition_json)
            item_type = item.item_type
            outcome = "rejected"
            feedback = {
                "message": "作答格式不符合要求，请检查后重试。",
                "retry_allowed": True,
            }
            if item_type in {"short_text", "structured_text"} and isinstance(answer, str):
                minimum = int(definition.get("minimum_characters", 1))
                if len(answer.strip()) >= minimum:
                    outcome = "submitted"
                    feedback = {
                        "message": "已记录你的独立解释；开放题只判定证据完整性，不伪装成自动判对。",
                        "retry_allowed": True,
                    }
                else:
                    feedback["message"] = f"请至少写 {minimum} 个字符，说明你的判断依据。"
            elif item_type == "single_choice" and isinstance(answer, str):
                option_ids = {
                    str(option.get("id"))
                    for option in definition.get("options", [])
                    if isinstance(option, dict) and option.get("id") is not None
                }
                if answer not in option_ids:
                    feedback["message"] = "请选择题目列出的一个选项。"
                elif answer == definition.get("correct_option_id"):
                    outcome = "correct"
                    feedback = {
                        "message": str(
                            definition.get(
                                "correct_feedback",
                                "判断成立；请保留你用来区分选项的依据。",
                            )
                        ),
                        "retry_allowed": False,
                    }
                else:
                    outcome = "incorrect"
                    feedback = {
                        "message": str(
                            definition.get(
                                "incorrect_feedback",
                                "这个选择仍把内容接触和独立应用混在一起；请回到导读后再判断。",
                            )
                        ),
                        "retry_allowed": True,
                    }
            elif item_type == "multiple_choice" and isinstance(answer, list):
                selected = {str(item_value) for item_value in answer}
                valid = {
                    str(option.get("id"))
                    for option in definition.get("options", [])
                    if isinstance(option, dict) and option.get("id") is not None
                }
                expected = {
                    str(item_value) for item_value in definition.get("correct_option_ids", [])
                }
                if not selected or not selected <= valid:
                    feedback["message"] = "请选择题目列出的一个或多个选项。"
                elif selected == expected:
                    outcome = "correct"
                    feedback = {
                        "message": str(
                            definition.get(
                                "correct_feedback",
                                "所选事实共同构成了可复查的判断依据。",
                            )
                        ),
                        "retry_allowed": False,
                    }
                else:
                    outcome = "incorrect"
                    feedback = {
                        "message": str(
                            definition.get(
                                "incorrect_feedback",
                                "仍有事实类别混淆；请分别判断环境事实和代码事实。",
                            )
                        ),
                        "retry_allowed": True,
                    }
            elif item_type == "true_false" and isinstance(answer, bool):
                if answer is bool(definition.get("correct_answer")):
                    outcome = "correct"
                    feedback = {
                        "message": str(definition.get("correct_feedback", "判断正确。")),
                        "retry_allowed": False,
                    }
                else:
                    outcome = "incorrect"
                    feedback = {
                        "message": str(
                            definition.get("incorrect_feedback", "请重新检查导读中的完成证据。")
                        ),
                        "retry_allowed": True,
                    }

            attempt_id = str(uuid.uuid4())
            created_at = now_utc()
            connection.execute(
                text(
                    """
                    INSERT INTO assessment_attempts
                    (id, session_id, assessment_item_id, answer_json, outcome,
                     feedback_json, created_at)
                    VALUES (:id, :session_id, :assessment_item_id, :answer_json, :outcome,
                            :feedback_json, :created_at)
                    """
                ),
                {
                    "id": attempt_id,
                    "session_id": session_id,
                    "assessment_item_id": assessment_item_id,
                    "answer_json": answer_json,
                    "outcome": outcome,
                    "feedback_json": json.dumps(
                        feedback,
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    "created_at": created_at,
                },
            )
        return {
            "id": attempt_id,
            "session_id": session_id,
            "assessment_item_id": assessment_item_id,
            "outcome": outcome,
            "feedback": feedback,
            "created_at": created_at.isoformat().replace("+00:00", "Z"),
        }

    def complete_stage(
        self,
        session_id: str,
        stage_key: str,
        response: dict[str, Any],
    ) -> dict[str, Any]:
        response_json = json.dumps(
            response,
            ensure_ascii=False,
            sort_keys=True,
        )
        if len(response_json.encode("utf-8")) > 16 * 1024:
            raise LearningConflict("单次阶段证据超过大小限制。")
        with self.engine.begin() as connection:
            session = connection.execute(
                text("SELECT * FROM learning_sessions WHERE id = :id"),
                {"id": session_id},
            ).first()
            if not session or session.status != "active":
                raise LearningConflict("学习会话当前不能推进。")
            lesson = self._lesson_for_task(connection, session.task_id)
            if not lesson:
                raise LearningConflict("内置试学会话继续使用保存与完成接口。")
            stages = json.loads(lesson.stages_json)
            stage_index = next(
                (
                    index
                    for index, stage in enumerate(stages)
                    if stage["key"] == stage_key
                ),
                None,
            )
            if stage_index is None or session.current_stage != stage_key:
                raise LearningConflict("只能完成当前课程阶段。")
            if stage_key == "reflection":
                raise LearningConflict("最终复盘请使用完成会话动作提交。")
            current_stage = stages[stage_index]
            group_id = current_stage.get("assessment_group_id")
            if group_id:
                group = connection.execute(
                    text(
                        "SELECT required FROM course_assessment_groups WHERE id = :group_id"
                    ),
                    {"group_id": group_id},
                ).first()
                if not group:
                    raise LearningConflict("课程包练习组索引缺失。")
                if bool(group.required):
                    required_rows = connection.execute(
                        text(
                            """
                            SELECT i.id, i.item_type
                            FROM course_assessment_group_items gi
                            JOIN course_assessment_items i ON i.id = gi.item_id
                            WHERE gi.group_id = :group_id
                            ORDER BY gi.sort_order, i.id
                            """
                        ),
                        {"group_id": group_id},
                    ).all()
                    latest = self._latest_attempts(connection, session_id)
                    missing = []
                    for row in required_rows:
                        attempt = latest.get(row.id)
                        accepted_outcomes = (
                            {"submitted", "correct"}
                            if row.item_type in {"short_text", "structured_text"}
                            else {"correct"}
                        )
                        if not attempt or attempt["outcome"] not in accepted_outcomes:
                            missing.append(row.id)
                    if missing:
                        raise LearningConflict(
                            "请先完成当前阶段全部必做练习，并修正未通过的判断题。"
                        )
            else:
                response_text = str(response.get("text", "")).strip()
                minimum = 20 if stage_key in {"retrieval", "instruction"} else 10
                if len(response_text) < minimum:
                    raise LearningConflict(f"请至少写 {minimum} 个字符，留下可恢复的独立思考证据。")
            if stage_index + 1 >= len(stages):
                raise LearningConflict("最终阶段请提交复盘并完成会话。")
            created_at = now_utc()
            connection.execute(
                text(
                    """
                    INSERT INTO session_stage_submissions
                    (id, session_id, stage_key, response_json, status, created_at)
                    VALUES (:id, :session_id, :stage_key, :response_json, 'completed', :created_at)
                    """
                ),
                {
                    "id": str(uuid.uuid4()),
                    "session_id": session_id,
                    "stage_key": stage_key,
                    "response_json": response_json,
                    "created_at": created_at,
                },
            )
            next_stage = stages[stage_index + 1]["key"]
            connection.execute(
                text(
                    """
                    UPDATE learning_sessions
                    SET current_stage = :next_stage, resume_json = '{}', updated_at = :updated_at
                    WHERE id = :id AND status = 'active'
                    """
                ),
                {
                    "id": session_id,
                    "next_stage": next_stage,
                    "updated_at": created_at,
                },
            )
        return self.session(session_id)

    def complete_session(self, session_id: str, reflection: str) -> dict[str, Any]:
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
            lesson = self._lesson_for_task(connection, session.task_id)
            review_prompt = "不用查看笔记，说明本次任务的目标与一个可验证例子。"
            review_due_at = timestamp
            evidence_payload: dict[str, Any] = {"reflection": reflection}
            if lesson:
                if len(reflection.strip()) < 40:
                    raise LearningConflict("请至少写 40 个字符，比较学习前判断、练习证据和下一步。")
                stages = json.loads(lesson.stages_json)
                if session.current_stage != "reflection" or stages[-1]["key"] != "reflection":
                    raise LearningConflict("请按课程阶段完成提取、导读和练习后再提交复盘。")
                submissions = self._stage_submissions(connection, session_id)
                missing_stages = [
                    stage["key"]
                    for stage in stages[:-1]
                    if stage["key"] not in submissions
                ]
                if missing_stages:
                    raise LearningConflict("仍有前置学习阶段没有完成证据。")
                connection.execute(
                    text(
                        """
                        INSERT INTO session_stage_submissions
                        (id, session_id, stage_key, response_json, status, created_at)
                        VALUES (:id, :session_id, 'reflection', :response_json,
                                'completed', :created_at)
                        """
                    ),
                    {
                        "id": str(uuid.uuid4()),
                        "session_id": session_id,
                        "response_json": json.dumps(
                            {"text": reflection.strip()},
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                        "created_at": timestamp,
                    },
                )
                attempts = self._latest_attempts(connection, session_id)
                evidence_payload = {
                    "lesson_definition_hash": lesson.definition_hash,
                    "completed_stages": [stage["key"] for stage in stages],
                    "assessment_outcomes": {
                        item_id: attempt["outcome"]
                        for item_id, attempt in attempts.items()
                    },
                    "reflection_recorded": True,
                }
                if lesson.delayed_review_json:
                    review_definition = json.loads(lesson.delayed_review_json)
                    review_prompt = str(review_definition.get("prompt", review_prompt))
                    delay_days = max(1, min(int(review_definition.get("delay_days", 2)), 30))
                    review_due_at = timestamp + timedelta(days=delay_days)
            elif len(reflection.strip()) < 3:
                raise LearningConflict("请先写下至少一句自己的复盘。")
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
                    "payload": json.dumps(
                        evidence_payload,
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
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
                    "prompt": review_prompt,
                    "due_at": review_due_at,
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

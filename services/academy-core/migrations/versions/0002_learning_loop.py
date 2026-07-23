"""建立课程、今日任务、学习会话、笔记和复习的最小业务闭环。"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0002_learning_loop"
down_revision = "0001_profile_files_packages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "courses",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("source_kind", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "enrollments",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("course_id", sa.String(length=64), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("role IN ('primary', 'exploration')", name="ck_enrollment_role"),
        sa.CheckConstraint(
            "status IN ('trial', 'active', 'paused', 'completed', 'withdrawn', 'trial_abandoned')",
            name="ck_enrollment_status",
        ),
    )
    op.create_index(
        "uq_enrollment_primary_slot",
        "enrollments",
        ["role"],
        unique=True,
        sqlite_where=sa.text("role = 'primary' AND status IN ('trial', 'active', 'paused')"),
    )
    op.create_index(
        "uq_enrollment_exploration_slot",
        "enrollments",
        ["role"],
        unique=True,
        sqlite_where=sa.text("role = 'exploration' AND status IN ('trial', 'active')"),
    )
    op.create_table(
        "learning_tasks",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("course_id", sa.String(length=64), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("estimated_minutes", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "learning_sessions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("task_id", sa.String(length=64), sa.ForeignKey("learning_tasks.id"), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("current_stage", sa.String(length=32), nullable=False),
        sa.Column("resume_json", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "uq_active_session_per_task",
        "learning_sessions",
        ["task_id"],
        unique=True,
        sqlite_where=sa.text("status = 'active'"),
    )
    op.create_table(
        "quick_notes",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("session_id", sa.String(length=36), sa.ForeignKey("learning_sessions.id"), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "review_tasks",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("course_id", sa.String(length=64), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "mastery_evidence",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("course_id", sa.String(length=64), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("task_id", sa.String(length=64), sa.ForeignKey("learning_tasks.id"), nullable=True),
        sa.Column("evidence_type", sa.String(length=32), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("mastery_evidence")
    op.drop_table("review_tasks")
    op.drop_table("quick_notes")
    op.drop_index("uq_active_session_per_task", table_name="learning_sessions")
    op.drop_table("learning_sessions")
    op.drop_table("learning_tasks")
    op.drop_index("uq_enrollment_exploration_slot", table_name="enrollments")
    op.drop_index("uq_enrollment_primary_slot", table_name="enrollments")
    op.drop_table("enrollments")
    op.drop_table("courses")

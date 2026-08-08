"""建立课程包驱动的课时、资源、测验、阶段证据与实验定义索引。"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0007_course_learning_delivery"
down_revision = "0006_notebook_recovery_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("learning_tasks") as batch:
        batch.add_column(sa.Column("target_definition_id", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("definition_hash", sa.String(length=64), nullable=True))

    op.create_table(
        "course_resources",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("course_id", sa.String(length=64), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("resource_key", sa.String(length=64), nullable=False),
        sa.Column("resource_type", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("content_text", sa.Text(), nullable=True),
        sa.Column("external_url", sa.Text(), nullable=True),
        sa.Column("definition_hash", sa.String(length=64), nullable=False),
        sa.UniqueConstraint("course_id", "resource_key", name="uq_course_resource_key"),
    )
    op.create_table(
        "course_assessment_groups",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("course_id", sa.String(length=64), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("group_key", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False),
        sa.Column("definition_hash", sa.String(length=64), nullable=False),
        sa.UniqueConstraint("course_id", "group_key", name="uq_course_assessment_group_key"),
    )
    op.create_table(
        "course_assessment_items",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("course_id", sa.String(length=64), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("item_key", sa.String(length=64), nullable=False),
        sa.Column("item_type", sa.String(length=32), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("definition_json", sa.Text(), nullable=False),
        sa.Column("definition_hash", sa.String(length=64), nullable=False),
        sa.UniqueConstraint("course_id", "item_key", name="uq_course_assessment_item_key"),
    )
    op.create_table(
        "course_assessment_group_items",
        sa.Column(
            "group_id",
            sa.String(length=64),
            sa.ForeignKey("course_assessment_groups.id"),
            primary_key=True,
        ),
        sa.Column(
            "item_id",
            sa.String(length=64),
            sa.ForeignKey("course_assessment_items.id"),
            primary_key=True,
        ),
        sa.Column("sort_order", sa.Integer(), nullable=False),
    )
    op.create_table(
        "course_lessons",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("course_id", sa.String(length=64), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("lesson_key", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("estimated_minutes", sa.Integer(), nullable=False),
        sa.Column("stages_json", sa.Text(), nullable=False),
        sa.Column("delayed_review_json", sa.Text(), nullable=True),
        sa.Column("definition_hash", sa.String(length=64), nullable=False),
        sa.UniqueConstraint("course_id", "lesson_key", name="uq_course_lesson_key"),
    )
    op.create_table(
        "session_stage_submissions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "session_id",
            sa.String(length=36),
            sa.ForeignKey("learning_sessions.id"),
            nullable=False,
        ),
        sa.Column("stage_key", sa.String(length=32), nullable=False),
        sa.Column("response_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('submitted', 'completed')",
            name="ck_session_stage_submission_status",
        ),
    )
    op.create_index(
        "ix_session_stage_submissions_session_stage",
        "session_stage_submissions",
        ["session_id", "stage_key", "created_at"],
    )
    op.create_table(
        "assessment_attempts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "session_id",
            sa.String(length=36),
            sa.ForeignKey("learning_sessions.id"),
            nullable=False,
        ),
        sa.Column(
            "assessment_item_id",
            sa.String(length=64),
            sa.ForeignKey("course_assessment_items.id"),
            nullable=False,
        ),
        sa.Column("answer_json", sa.Text(), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("feedback_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('correct', 'incorrect', 'submitted', 'rejected')",
            name="ck_assessment_attempt_outcome",
        ),
    )
    op.create_index(
        "ix_assessment_attempts_session_item",
        "assessment_attempts",
        ["session_id", "assessment_item_id", "created_at"],
    )

    with op.batch_alter_table("lab_definitions") as batch:
        batch.add_column(
            sa.Column(
                "source_kind",
                sa.String(length=32),
                nullable=False,
                server_default="built_in",
            )
        )
        batch.add_column(sa.Column("definition_json", sa.Text(), nullable=True))
        batch.add_column(sa.Column("definition_hash", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("learning_task_id", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("lab_definitions") as batch:
        batch.drop_column("learning_task_id")
        batch.drop_column("definition_hash")
        batch.drop_column("definition_json")
        batch.drop_column("source_kind")
    op.drop_index("ix_assessment_attempts_session_item", table_name="assessment_attempts")
    op.drop_table("assessment_attempts")
    op.drop_index(
        "ix_session_stage_submissions_session_stage",
        table_name="session_stage_submissions",
    )
    op.drop_table("session_stage_submissions")
    op.drop_table("course_lessons")
    op.drop_table("course_assessment_group_items")
    op.drop_table("course_assessment_items")
    op.drop_table("course_assessment_groups")
    op.drop_table("course_resources")
    with op.batch_alter_table("learning_tasks") as batch:
        batch.drop_column("definition_hash")
        batch.drop_column("target_definition_id")

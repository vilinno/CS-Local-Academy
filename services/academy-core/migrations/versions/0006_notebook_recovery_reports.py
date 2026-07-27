"""增加 Notebook Runner 输出、恢复案例与本地学习报告。"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0006_notebook_recovery_reports"
down_revision = "0005_course_package_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("lab_definitions") as batch:
        batch.drop_constraint("ck_lab_runner_type", type_="check")
        batch.create_check_constraint(
            "ck_lab_runner_type",
            "runner_type IN ('python_project', 'notebook')",
        )

    with op.batch_alter_table("test_runs") as batch:
        batch.add_column(sa.Column("notebook_output_json", sa.Text(), nullable=True))
        batch.add_column(sa.Column("runner_image_digest", sa.String(length=160), nullable=True))

    op.create_table(
        "recovery_cases",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "enrollment_id",
            sa.String(length=36),
            sa.ForeignKey("enrollments.id"),
            nullable=True,
        ),
        sa.Column(
            "session_id",
            sa.String(length=36),
            sa.ForeignKey("learning_sessions.id"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("cause", sa.String(length=32), nullable=True),
        sa.Column("cause_note", sa.Text(), nullable=True),
        sa.Column("diagnostic_json", sa.Text(), nullable=True),
        sa.Column("applied_action", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('open', 'cause_recorded', 'diagnosed', 'applied')",
            name="ck_recovery_case_status",
        ),
        sa.CheckConstraint(
            "cause IS NULL OR cause IN "
            "('schedule', 'environment', 'knowledge', 'health', 'unknown')",
            name="ck_recovery_case_cause",
        ),
        sa.CheckConstraint(
            "applied_action IS NULL OR applied_action IN "
            "('resume_session', 'review_first', 'reduce_load', 'fix_environment')",
            name="ck_recovery_case_action",
        ),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_open_recovery_case "
        "ON recovery_cases ((1)) "
        "WHERE status IN ('open', 'cause_recorded', 'diagnosed')"
    )

    op.create_table(
        "learning_reports",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("report_type", sa.String(length=32), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True, unique=True),
        sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("content_json", sa.Text(), nullable=False),
        sa.Column("markdown", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "report_type IN ('progress', 'recovery')",
            name="ck_learning_report_type",
        ),
    )


def downgrade() -> None:
    op.drop_table("learning_reports")
    op.drop_index("uq_open_recovery_case", table_name="recovery_cases")
    op.drop_table("recovery_cases")
    with op.batch_alter_table("test_runs") as batch:
        batch.drop_column("runner_image_digest")
        batch.drop_column("notebook_output_json")
    with op.batch_alter_table("lab_definitions") as batch:
        batch.drop_constraint("ck_lab_runner_type", type_="check")
        batch.create_check_constraint(
            "ck_lab_runner_type",
            "runner_type IN ('python_project')",
        )

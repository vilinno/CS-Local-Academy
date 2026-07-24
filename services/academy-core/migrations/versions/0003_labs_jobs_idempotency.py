"""建立 M4 工作区、不可变快照、测试运行与公开用例结果。"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0003_labs_jobs_idempotency"
down_revision = "0002_learning_loop"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lab_definitions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("course_id", sa.String(length=64), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("runner_type", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("runner_type IN ('python_project')", name="ck_lab_runner_type"),
    )
    op.create_table(
        "lab_workspaces",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "lab_definition_id",
            sa.String(length=64),
            sa.ForeignKey("lab_definitions.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('ready', 'running', 'needs_attention')",
            name="ck_lab_workspace_status",
        ),
    )
    op.create_index(
        "uq_ready_workspace_per_lab",
        "lab_workspaces",
        ["lab_definition_id"],
        unique=True,
        sqlite_where=sa.text("status IN ('ready', 'running')"),
    )
    op.create_table(
        "workspace_snapshots",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.String(length=36),
            sa.ForeignKey("lab_workspaces.id"),
            nullable=False,
        ),
        sa.Column("manifest_hash", sa.String(length=64), nullable=False),
        sa.Column("file_count", sa.Integer(), nullable=False),
        sa.Column("total_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_id", "manifest_hash", name="uq_workspace_manifest"),
    )
    op.create_table(
        "test_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.String(length=36),
            sa.ForeignKey("lab_workspaces.id"),
            nullable=False,
        ),
        sa.Column(
            "snapshot_id",
            sa.String(length=36),
            sa.ForeignKey("workspace_snapshots.id"),
            nullable=False,
        ),
        sa.Column("job_id", sa.String(length=36), nullable=False, unique=True),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("max_score", sa.Integer(), nullable=True),
        sa.Column("reflection", sa.Text(), nullable=True),
        sa.Column("public_summary_json", sa.Text(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('run', 'test')", name="ck_test_run_kind"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed', 'cancelled', "
            "'cancelled_with_force', 'interrupted', 'cleanup_required')",
            name="ck_test_run_status",
        ),
    )
    op.create_table(
        "test_run_cases",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "test_run_id",
            sa.String(length=36),
            sa.ForeignKey("test_runs.id"),
            nullable=False,
        ),
        sa.Column("public_id", sa.String(length=64), nullable=False),
        sa.Column("visibility", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.Column("max_points", sa.Integer(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.CheckConstraint("visibility IN ('public', 'hidden')", name="ck_test_case_visibility"),
        sa.CheckConstraint("status IN ('passed', 'failed', 'error')", name="ck_test_case_status"),
        sa.UniqueConstraint("test_run_id", "public_id", name="uq_test_run_public_case"),
    )


def downgrade() -> None:
    op.drop_table("test_run_cases")
    op.drop_table("test_runs")
    op.drop_table("workspace_snapshots")
    op.drop_index("uq_ready_workspace_per_lab", table_name="lab_workspaces")
    op.drop_table("lab_workspaces")
    op.drop_table("lab_definitions")

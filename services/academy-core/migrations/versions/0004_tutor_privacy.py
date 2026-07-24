"""建立 M5 私教请求审计和安全结构化响应。"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0004_tutor_privacy"
down_revision = "0003_labs_jobs_idempotency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tutor_requests",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("preview_id", sa.String(length=36), nullable=False, unique=True),
        sa.Column(
            "test_run_id",
            sa.String(length=36),
            sa.ForeignKey("test_runs.id"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("hint_level", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("response_json", sa.Text(), nullable=False),
        sa.Column("validation_status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "hint_level IN ('knowledge_recall', 'diagnostic_questions', 'structured_decomposition')",
            name="ck_tutor_hint_level",
        ),
        sa.CheckConstraint(
            "status IN ('completed', 'failed', 'invalidated')",
            name="ck_tutor_request_status",
        ),
        sa.CheckConstraint(
            "validation_status IN ('passed', 'blocked', 'safe_fallback')",
            name="ck_tutor_validation_status",
        ),
    )


def downgrade() -> None:
    op.drop_table("tutor_requests")

"""补齐课程包信任、执行审计与活动修读的可追溯字段。"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0005_course_package_lifecycle"
down_revision = "0004_tutor_privacy"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("course_packages") as batch:
        batch.add_column(sa.Column("trust_record_json", sa.Text(), nullable=True))
        batch.add_column(sa.Column("execution_audit_json", sa.Text(), nullable=True))
        batch.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))

    with op.batch_alter_table("enrollments") as batch:
        batch.add_column(sa.Column("package_version", sa.String(length=32), nullable=True))
        batch.add_column(sa.Column("content_hash", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("lock_hash", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("grader_version", sa.String(length=128), nullable=True))
        batch.add_column(sa.Column("environment_digests_json", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("enrollments") as batch:
        batch.drop_column("environment_digests_json")
        batch.drop_column("grader_version")
        batch.drop_column("lock_hash")
        batch.drop_column("content_hash")
        batch.drop_column("package_version")

    with op.batch_alter_table("course_packages") as batch:
        batch.drop_column("updated_at")
        batch.drop_column("execution_audit_json")
        batch.drop_column("trust_record_json")

"""建立本地教材索引、定位片段与学习笔记。"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0008_local_materials_notes"
down_revision = "0007_course_learning_delivery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_documents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "file_record_id",
            sa.String(length=36),
            sa.ForeignKey("file_records.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "course_id",
            sa.String(length=64),
            sa.ForeignKey("courses.id"),
            nullable=True,
        ),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("source_name", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("locator_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('ready', 'text_unavailable')",
            name="ck_user_document_status",
        ),
        sa.CheckConstraint(
            "page_count IS NULL OR page_count >= 0",
            name="ck_user_document_page_count",
        ),
        sa.CheckConstraint(
            "locator_count >= 0",
            name="ck_user_document_locator_count",
        ),
    )
    op.create_index(
        "ix_user_documents_course_created",
        "user_documents",
        ["course_id", "created_at"],
    )
    op.create_table(
        "document_locators",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "document_id",
            sa.String(length=36),
            sa.ForeignKey("user_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("locator_type", sa.String(length=24), nullable=False),
        sa.Column("label", sa.String(length=255), nullable=False),
        sa.Column("position_start", sa.Integer(), nullable=False),
        sa.Column("position_end", sa.Integer(), nullable=False),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "locator_type IN ('page', 'section', 'line_range')",
            name="ck_document_locator_type",
        ),
        sa.CheckConstraint(
            "position_start >= 1 AND position_end >= position_start",
            name="ck_document_locator_position",
        ),
        sa.UniqueConstraint(
            "document_id",
            "sort_order",
            name="uq_document_locator_sort_order",
        ),
    )
    op.create_index(
        "ix_document_locators_document_position",
        "document_locators",
        ["document_id", "sort_order"],
    )
    op.create_table(
        "learning_notes",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("body_markdown", sa.Text(), nullable=False),
        sa.Column(
            "course_id",
            sa.String(length=64),
            sa.ForeignKey("courses.id"),
            nullable=True,
        ),
        sa.Column("unit_key", sa.String(length=64), nullable=True),
        sa.Column("objective_key", sa.String(length=128), nullable=True),
        sa.Column(
            "session_id",
            sa.String(length=36),
            sa.ForeignKey("learning_sessions.id"),
            nullable=True,
        ),
        sa.Column(
            "workspace_id",
            sa.String(length=36),
            sa.ForeignKey("lab_workspaces.id"),
            nullable=True,
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version >= 1", name="ck_learning_note_version"),
    )
    op.create_index(
        "ix_learning_notes_course_updated",
        "learning_notes",
        ["course_id", "updated_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_learning_notes_course_updated", table_name="learning_notes")
    op.drop_table("learning_notes")
    op.drop_index(
        "ix_document_locators_document_position",
        table_name="document_locators",
    )
    op.drop_table("document_locators")
    op.drop_index("ix_user_documents_course_created", table_name="user_documents")
    op.drop_table("user_documents")

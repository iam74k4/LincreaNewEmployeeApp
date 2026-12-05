"""抜き取り確認（要件 F-314）

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-05
"""
from alembic import op
import sqlalchemy as sa


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "spot_check",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.String(length=32), sa.ForeignKey("test_session.id"), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("sheet_id", sa.String(length=64), sa.ForeignKey("sheet.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_no", sa.Integer(), nullable=False),
        sa.Column("scan_page_id", sa.Integer(), nullable=True),
        sa.Column("read", sa.String(length=8), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("stage", sa.Integer(), nullable=False),
        sa.Column("truth", sa.String(length=8), nullable=True),
        sa.Column("checked_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_spot_check_session_id", "spot_check", ["session_id"])


def downgrade() -> None:
    op.drop_index("ix_spot_check_session_id", "spot_check")
    op.drop_table("spot_check")

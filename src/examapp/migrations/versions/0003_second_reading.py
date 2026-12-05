"""二次判定の記録（読取の段階・一次との一致・二次の読み）

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-05
"""
from alembic import op
import sqlalchemy as sa


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("reading") as b:
        b.add_column(sa.Column("stage", sa.Integer(), nullable=False, server_default="1"))
        b.add_column(sa.Column("agreed", sa.Boolean(), nullable=True))
        b.add_column(sa.Column("second", sa.String(length=8), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("reading") as b:
        b.drop_column("second")
        b.drop_column("agreed")
        b.drop_column("stage")

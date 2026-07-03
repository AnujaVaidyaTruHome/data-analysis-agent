"""phase3 sessions

Revision ID: 0004_phase3_sessions
Revises: 0003
Create Date: 2026-07-03 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_phase3_sessions"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "sessions",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("last_active_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "messages",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("session_id", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("run_id", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["sessions.id"]),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    with op.batch_alter_table("datasets") as batch_op:
        batch_op.add_column(sa.Column("pii_json", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("workbook_id", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("session_id", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("parent_dataset_id", sa.Text(), nullable=True))

    with op.batch_alter_table("runs") as batch_op:
        batch_op.add_column(sa.Column("session_id", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("assumptions_json", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("runs") as batch_op:
        batch_op.drop_column("assumptions_json")
        batch_op.drop_column("session_id")

    with op.batch_alter_table("datasets") as batch_op:
        batch_op.drop_column("parent_dataset_id")
        batch_op.drop_column("session_id")
        batch_op.drop_column("workbook_id")
        batch_op.drop_column("pii_json")

    op.drop_table("messages")
    op.drop_table("sessions")

"""meeting_summaries: structured insights (decisions, action items, sources)

Revision ID: e7a3f1c9b2d4
Revises: c4e1a2b7d9f0
Create Date: 2026-12-14 10:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e7a3f1c9b2d4"  # pragma: allowlist secret
down_revision: Union[str, Sequence[str], None] = "c4e1a2b7d9f0"  # pragma: allowlist secret
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("meeting_summaries") as batch:
        batch.add_column(sa.Column("insights_json", sa.Text(), nullable=True))
        batch.add_column(sa.Column("insights_error", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("meeting_summaries") as batch:
        batch.drop_column("insights_error")
        batch.drop_column("insights_json")

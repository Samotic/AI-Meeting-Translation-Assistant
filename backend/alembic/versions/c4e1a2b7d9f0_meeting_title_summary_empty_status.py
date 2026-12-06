"""meeting title/start/duration, segment providers + 'empty' status, meeting_summaries

Revision ID: c4e1a2b7d9f0
Revises: 9d85cc4624d9
Create Date: 2026-12-07 10:00:00.000000

Live meeting integration (integration/final-live-meeting-mvp):
- meeting_sessions: title, started_at, duration_ms
- transcript_segments: asr_provider, mt_provider; status 'empty' for silent
  chunks (error_code NO_SPEECH), so the failed/error_code invariant becomes
  "failed or empty requires an error_code"
- meeting_summaries: one AI summary per meeting (cascade-deleted with it)
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c4e1a2b7d9f0"  # pragma: allowlist secret
down_revision: Union[str, Sequence[str], None] = "9d85cc4624d9"  # pragma: allowlist secret
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_SEGMENT_STATUS = sa.Enum("pending", "success", "failed", name="segment_status", native_enum=False, create_constraint=True)
NEW_SEGMENT_STATUS = sa.Enum("pending", "success", "failed", "empty", name="segment_status", native_enum=False, create_constraint=True)
OLD_ERROR_RULE = "(status = 'failed' AND error_code IS NOT NULL AND error_code <> '') OR (status <> 'failed' AND error_code IS NULL)"
NEW_ERROR_RULE = ("(status IN ('failed', 'empty') AND error_code IS NOT NULL AND error_code <> '') "
                  "OR (status NOT IN ('failed', 'empty') AND error_code IS NULL)")


def upgrade() -> None:
    with op.batch_alter_table("meeting_sessions") as batch:
        batch.add_column(sa.Column("title", sa.String(length=200), nullable=True))
        batch.add_column(sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("duration_ms", sa.Integer(), nullable=True))

    with op.batch_alter_table("transcript_segments", recreate="always") as batch:
        batch.add_column(sa.Column("asr_provider", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("mt_provider", sa.String(length=64), nullable=True))
        batch.drop_constraint(op.f("ck_transcript_segments_failed_requires_error_code"), type_="check")
        batch.alter_column("status", existing_type=OLD_SEGMENT_STATUS, type_=NEW_SEGMENT_STATUS,
                           existing_nullable=False, existing_server_default="pending")
        batch.create_check_constraint("failed_requires_error_code", NEW_ERROR_RULE)

    op.create_table(
        "meeting_summaries",
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.Enum("pending", "completed", "failed", name="summary_status", native_enum=False,
                                    create_constraint=True), server_default="pending", nullable=False),
        sa.Column("summary_markdown", sa.Text(), nullable=True),
        sa.Column("overview", sa.Text(), nullable=True),
        sa.Column("key_points_json", sa.Text(), nullable=True),
        sa.Column("decisions_json", sa.Text(), nullable=True),
        sa.Column("action_items_json", sa.Text(), nullable=True),
        sa.Column("open_questions_json", sa.Text(), nullable=True),
        sa.Column("provider", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.CheckConstraint("(status = 'failed' AND error_code IS NOT NULL AND error_code <> '') "
                           "OR (status <> 'failed' AND error_code IS NULL)",
                           name=op.f("ck_meeting_summaries_failed_summary_requires_error_code")),
        sa.ForeignKeyConstraint(["session_id"], ["meeting_sessions.id"],
                                name=op.f("fk_meeting_summaries_session_id_meeting_sessions"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("session_id", name=op.f("pk_meeting_summaries")),
    )


def downgrade() -> None:
    op.drop_table("meeting_summaries")
    # Silent chunks did not exist before this revision.
    op.execute("DELETE FROM transcript_segments WHERE status = 'empty'")
    with op.batch_alter_table("transcript_segments", recreate="always") as batch:
        batch.drop_constraint(op.f("ck_transcript_segments_failed_requires_error_code"), type_="check")
        batch.alter_column("status", existing_type=NEW_SEGMENT_STATUS, type_=OLD_SEGMENT_STATUS,
                           existing_nullable=False, existing_server_default="pending")
        batch.create_check_constraint("failed_requires_error_code", OLD_ERROR_RULE)
        batch.drop_column("mt_provider")
        batch.drop_column("asr_provider")
    with op.batch_alter_table("meeting_sessions") as batch:
        batch.drop_column("duration_ms")
        batch.drop_column("started_at")
        batch.drop_column("title")

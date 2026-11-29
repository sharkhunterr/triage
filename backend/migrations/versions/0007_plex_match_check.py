"""plex match check: the checks, the Plex corrections, the match scans; audit events name their check

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-29 16:31:14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import triage.models.base

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "match_scan",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("manager", sa.String(length=8), nullable=False),
        sa.Column("root_folder_path", sa.String(length=500), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("done", sa.Integer(), nullable=False),
        sa.Column("counts", sa.JSON(), nullable=False),
        sa.Column("started_at", triage.models.base.UTCDateTime(), nullable=False),
        sa.Column("finished_at", triage.models.base.UTCDateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_match_scan")),
    )
    op.create_table(
        "match_check",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("manager_id", sa.Integer(), nullable=False),
        sa.Column("manager_title", sa.String(length=300), nullable=False),
        sa.Column("manager_year", sa.Integer(), nullable=True),
        sa.Column("manager_ids", sa.JSON(), nullable=False),
        sa.Column("manager_folder", sa.String(length=500), nullable=False),
        sa.Column("request", sa.JSON(), nullable=True),
        sa.Column("plex_items", sa.JSON(), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("request_mismatch", sa.Boolean(), nullable=False),
        sa.Column("facts", sa.JSON(), nullable=False),
        sa.Column("trigger", sa.String(length=10), nullable=False),
        sa.Column("scan_id", sa.Integer(), nullable=True),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("auto_fix_blocked", sa.Boolean(), nullable=False),
        sa.Column("checked_at", triage.models.base.UTCDateTime(), nullable=False),
        sa.Column("superseded_by", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["scan_id"], ["match_scan.id"], name=op.f("fk_match_check_scan_id_match_scan")
        ),
        sa.ForeignKeyConstraint(
            ["superseded_by"], ["match_check.id"], name=op.f("fk_match_check_superseded_by_match_check")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_match_check")),
    )
    with op.batch_alter_table("match_check", schema=None) as batch_op:
        batch_op.create_index("ix_match_check_kind_manager_id", ["kind", "manager_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_match_check_outcome"), ["outcome"], unique=False)
        batch_op.create_index(batch_op.f("ix_match_check_state"), ["state"], unique=False)

    op.create_table(
        "plex_correction",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("match_check_id", sa.Integer(), nullable=False),
        sa.Column("rating_key", sa.String(length=32), nullable=False),
        sa.Column("previous_guid", sa.String(length=300), nullable=False),
        sa.Column("previous_title", sa.String(length=300), nullable=False),
        sa.Column("previous_year", sa.Integer(), nullable=True),
        sa.Column("target_ids", sa.JSON(), nullable=False),
        sa.Column("new_guid", sa.String(length=300), nullable=True),
        sa.Column("new_title", sa.String(length=300), nullable=True),
        sa.Column("new_year", sa.Integer(), nullable=True),
        sa.Column("actor", sa.String(length=8), nullable=False),
        sa.Column("state", sa.String(length=12), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", triage.models.base.UTCDateTime(), nullable=False),
        sa.Column("undone_at", triage.models.base.UTCDateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["match_check_id"], ["match_check.id"], name=op.f("fk_plex_correction_match_check_id_match_check")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plex_correction")),
    )
    with op.batch_alter_table("plex_correction", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_plex_correction_match_check_id"), ["match_check_id"], unique=False
        )

    with op.batch_alter_table("audit_event", schema=None) as batch_op:
        batch_op.add_column(sa.Column("match_check_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("audit_event", schema=None) as batch_op:
        batch_op.drop_column("match_check_id")

    with op.batch_alter_table("plex_correction", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_plex_correction_match_check_id"))

    op.drop_table("plex_correction")
    with op.batch_alter_table("match_check", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_match_check_state"))
        batch_op.drop_index(batch_op.f("ix_match_check_outcome"))
        batch_op.drop_index("ix_match_check_kind_manager_id")

    op.drop_table("match_check")
    op.drop_table("match_scan")

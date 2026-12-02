"""radarr replacements: a wrong title replaced by the right one, files kept (#49)

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-02 13:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import triage.models.base

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "radarr_replacement",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("match_check_id", sa.Integer(), sa.ForeignKey("match_check.id"), nullable=False),
        sa.Column("old_movie_id", sa.Integer(), nullable=False),
        sa.Column("old_tmdb_id", sa.Integer(), nullable=True),
        sa.Column("old_title", sa.String(300), nullable=False),
        sa.Column("old_year", sa.Integer(), nullable=True),
        sa.Column("new_movie_id", sa.Integer(), nullable=True),
        sa.Column("new_tmdb_id", sa.Integer(), nullable=False),
        sa.Column("new_title", sa.String(300), nullable=True),
        sa.Column("new_year", sa.Integer(), nullable=True),
        sa.Column("folder", sa.String(500), nullable=False),
        sa.Column("actor", sa.String(8), nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", triage.models.base.UTCDateTime(), nullable=False),
        sa.Column("undone_at", triage.models.base.UTCDateTime(), nullable=True),
    )
    op.create_index("ix_radarr_replacement_match_check_id", "radarr_replacement", ["match_check_id"])


def downgrade() -> None:
    op.drop_index("ix_radarr_replacement_match_check_id", table_name="radarr_replacement")
    op.drop_table("radarr_replacement")

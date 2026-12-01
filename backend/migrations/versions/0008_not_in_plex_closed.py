"""plex match check: files Plex has not picked up yet are no longer an open problem

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-01 15:30:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "UPDATE match_check SET state = 'closed' "
        "WHERE state = 'open' AND outcome = 'not_in_plex' AND request_mismatch = 0"
    )


def downgrade() -> None:
    pass  # which ones were open is not kept

"""plex corrections: the poster Plex shows, besides a match change and a split (#48)

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-02 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("plex_correction") as batch:
        # {"previous": …, "new": …}: Plex's poster keys can be long addresses
        batch.add_column(sa.Column("poster_keys", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("plex_correction") as batch:
        batch.drop_column("poster_keys")

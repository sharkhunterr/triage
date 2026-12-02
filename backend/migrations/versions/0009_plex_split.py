"""plex corrections: a split of an item that merged two titles, besides a match change (#43)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-02 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("plex_correction") as batch:
        batch.add_column(sa.Column("action", sa.String(8), nullable=False, server_default="match"))
        batch.add_column(sa.Column("split_keys", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("plex_correction") as batch:
        batch.drop_column("split_keys")
        batch.drop_column("action")

"""meme_stats.share_weight: how likely a meme is to be sent to a friend.

Written hourly by calculate_meme_share_weight; feed engines multiply their score by it.

Revision ID: a6d3f8b1c052
Revises: 5d7b20f3c918
Create Date: 2026-12-30
"""

from alembic import op

revision = "a6d3f8b1c052"
down_revision = "5d7b20f3c918"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(
        "ALTER TABLE meme_stats ADD COLUMN share_weight DOUBLE PRECISION NOT NULL DEFAULT 1"
    )


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute("ALTER TABLE meme_stats DROP COLUMN share_weight")

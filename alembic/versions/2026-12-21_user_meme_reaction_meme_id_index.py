"""Planner fixes for the meme_stats and user_meme_source_stats jobs.

ix_user_meme_reaction_meme_id: the 15-minute meme_stats job reads every reaction
of ~2,000 recently active memes. With only the (user_id, meme_id) primary key, each
meme was a skip scan with one index search per user: ~100 s per run on prod.

user_meme_reaction_user_meme_ndistinct: PG19 eager aggregation estimated that
grouping reactions by (user_id, meme_id), the primary key, would collapse 15.6M
rows to 2.7M, and pre-aggregated by it in key order (~35 s per user_meme_source_stats
run). The statistics tell the planner the pair is unique.

Revision ID: 3e8a5c1f9b2d
Revises: 7d2e9b4c1a6f
Create Date: 2026-12-21
"""

from alembic import op

revision = "3e8a5c1f9b2d"
down_revision = "7d2e9b4c1a6f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        # A failed CONCURRENTLY build leaves an INVALID index; drop it so reruns rebuild.
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_user_meme_reaction_meme_id")
        op.execute(
            "CREATE INDEX CONCURRENTLY ix_user_meme_reaction_meme_id "
            "ON user_meme_reaction (meme_id)"
        )
    op.execute(
        "CREATE STATISTICS IF NOT EXISTS user_meme_reaction_user_meme_ndistinct (ndistinct) "
        "ON user_id, meme_id FROM user_meme_reaction"
    )
    op.execute("ANALYZE user_meme_reaction")


def downgrade() -> None:
    op.execute("DROP STATISTICS IF EXISTS user_meme_reaction_user_meme_ndistinct")
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_user_meme_reaction_meme_id")

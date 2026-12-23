"""v_user_lifecycle: new / active / dormant / churned for every user.

Boundaries come from the chance of a tap within the next 28 days
(docs/analyst/research/2026-12-23-retention/blocks-and-lifecycle.md):
new 24%, active 59%, dormant 6%, churned under 1%.
Reads user_stats, so it lags reactions by one run of the stats job.

Revision ID: c4e8a1d73f60
Revises: 9b2f6d1e4a73
Create Date: 2026-12-23
"""

from alembic import op

revision = "c4e8a1d73f60"
down_revision = "9b2f6d1e4a73"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE VIEW v_user_lifecycle AS
        SELECT
            U.id AS user_id,
            CASE
                WHEN U.blocked_bot_at IS NOT NULL OR U.type = 'blocked_bot' THEN 'churned'
                WHEN U.created_at >= now() - INTERVAL '7 days' THEN 'new'
                WHEN S.last_reaction_at IS NULL THEN 'churned'
                WHEN S.last_reaction_at >= now() - INTERVAL '28 days' THEN 'active'
                WHEN S.last_reaction_at < now() - INTERVAL '365 days' THEN 'churned'
                WHEN S.last_reaction_at < now() - INTERVAL '180 days'
                    AND S.nlikes + S.ndislikes < 30 THEN 'churned'
                ELSE 'dormant'
            END AS lifecycle
        FROM "user" U
        LEFT JOIN user_stats S ON S.user_id = U.id
        """
    )


def downgrade() -> None:
    op.execute("DROP VIEW v_user_lifecycle")

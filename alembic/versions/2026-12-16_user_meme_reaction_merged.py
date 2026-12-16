"""Keep user_meme_reaction rows of memes merged away by dedup."""

from alembic import op

revision = "c4f1a8e2d7b3"
down_revision = "e3a7c1f9b2d4"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    -- FKs lock "user" and meme briefly; never queue the feed behind a long lock
    SET lock_timeout = '5s';
    CREATE TABLE user_meme_reaction_merged (
        user_id BIGINT NOT NULL REFERENCES "user" (id) ON DELETE CASCADE,
        meme_id INTEGER NOT NULL REFERENCES meme (id) ON DELETE CASCADE,
        recommended_by VARCHAR NOT NULL,
        sent_at TIMESTAMP NOT NULL,
        reaction_id INTEGER,
        reacted_at TIMESTAMP,
        merged_at TIMESTAMP NOT NULL DEFAULT now(),
        PRIMARY KEY (user_id, meme_id)
    )
    """)


def downgrade():
    op.execute("DROP TABLE user_meme_reaction_merged")

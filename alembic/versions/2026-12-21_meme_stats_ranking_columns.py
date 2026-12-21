"""Copy meme ranking columns onto meme_stats so engines never read the wide meme row.

Revision ID: 7d2e9b4c1a6f
Revises: c4f1a8e2d7b3
Create Date: 2026-12-21
"""

from alembic import op

revision = "7d2e9b4c1a6f"
down_revision = "c4f1a8e2d7b3"
branch_labels = None
depends_on = None

RECONCILE_SQL = """
UPDATE meme_stats MS
SET language_code = M.language_code,
    meme_source_id = M.meme_source_id,
    status = M.status,
    ocr_words = meme_ocr_word_count(M.ocr_result)
FROM meme M
WHERE M.id = MS.meme_id
    AND (MS.language_code, MS.meme_source_id, MS.status, MS.ocr_words)
        IS DISTINCT FROM
        (M.language_code, M.meme_source_id, M.status, meme_ocr_word_count(M.ocr_result))
"""


def upgrade() -> None:
    op.execute("""
    SET LOCAL lock_timeout = '5s';

    ALTER TABLE meme_stats
        ADD COLUMN IF NOT EXISTS language_code VARCHAR,
        ADD COLUMN IF NOT EXISTS meme_source_id INTEGER,
        ADD COLUMN IF NOT EXISTS status VARCHAR,
        ADD COLUMN IF NOT EXISTS ocr_words INTEGER;

    CREATE OR REPLACE FUNCTION meme_ocr_word_count(ocr_result jsonb) RETURNS integer
    LANGUAGE sql IMMUTABLE AS $$
        SELECT CASE WHEN ocr_text = '' THEN 0
                    ELSE cardinality(regexp_split_to_array(ocr_text, '[[:space:]]+')) END
        FROM (
            SELECT trim(coalesce(
                ocr_result->>'text', ocr_result->'raw_result'->>'ocr_text', ''
            )) AS ocr_text
        ) t
    $$;

    CREATE OR REPLACE FUNCTION sync_meme_stats_ranking_columns() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE
        target_meme_id integer;
    BEGIN
        IF TG_TABLE_NAME = 'meme' THEN
            target_meme_id := NEW.id;
        ELSE
            target_meme_id := NEW.meme_id;
        END IF;
        UPDATE meme_stats MS
        SET language_code = M.language_code,
            meme_source_id = M.meme_source_id,
            status = M.status,
            ocr_words = meme_ocr_word_count(M.ocr_result)
        FROM meme M
        WHERE M.id = target_meme_id AND MS.meme_id = target_meme_id;
        RETURN NULL;
    END
    $$;

    DROP TRIGGER IF EXISTS meme_stats_ranking_columns_on_insert ON meme_stats;
    CREATE TRIGGER meme_stats_ranking_columns_on_insert
    AFTER INSERT ON meme_stats
    FOR EACH ROW EXECUTE FUNCTION sync_meme_stats_ranking_columns();

    DROP TRIGGER IF EXISTS meme_stats_ranking_columns_on_meme_update ON meme;
    CREATE TRIGGER meme_stats_ranking_columns_on_meme_update
    AFTER UPDATE OF status, language_code, meme_source_id, ocr_result ON meme
    FOR EACH ROW
    WHEN (
        OLD.status IS DISTINCT FROM NEW.status
        OR OLD.language_code IS DISTINCT FROM NEW.language_code
        OR OLD.meme_source_id IS DISTINCT FROM NEW.meme_source_id
        OR OLD.ocr_result IS DISTINCT FROM NEW.ocr_result
    )
    EXECUTE FUNCTION sync_meme_stats_ranking_columns();
    """)
    with op.get_context().autocommit_block():
        # A re-checked row keeps the meme values the first pass read at its start,
        # undoing trigger updates made meanwhile; the second pass repairs those.
        for _ in range(2):
            op.execute(RECONCILE_SQL)
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_meme_stats_ok_language_code")
        op.execute(
            "CREATE INDEX CONCURRENTLY ix_meme_stats_ok_language_code "
            "ON meme_stats (language_code) WHERE status = 'ok'"
        )


def downgrade() -> None:
    op.execute("""
    SET LOCAL lock_timeout = '5s';
    DROP TRIGGER IF EXISTS meme_stats_ranking_columns_on_meme_update ON meme;
    DROP TRIGGER IF EXISTS meme_stats_ranking_columns_on_insert ON meme_stats;
    DROP FUNCTION IF EXISTS sync_meme_stats_ranking_columns();
    DROP FUNCTION IF EXISTS meme_ocr_word_count(jsonb);
    DROP INDEX IF EXISTS ix_meme_stats_ok_language_code;
    ALTER TABLE meme_stats
        DROP COLUMN language_code,
        DROP COLUMN meme_source_id,
        DROP COLUMN status,
        DROP COLUMN ocr_words;
    """)

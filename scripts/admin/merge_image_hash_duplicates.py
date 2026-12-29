"""Merge live memes that are the same picture in the same language (exact dHash).

New memes are merged on arrival; this handles copies that were live before that, and
those found by backfill_image_hash.py. The published copy stays, else the oldest one.
Resumable. Undo: meme.duplicate_of and user_meme_reaction_merged keep the originals.

    docker compose exec app python -m scripts.admin.merge_image_hash_duplicates --limit 20
"""

import argparse
import asyncio
import json
import logging

from sqlalchemy import text

from src.database import fetch_all
from src.storage.deduplication.finder import same_caption_sql
from src.storage.deduplication.resolver import resolve_duplicate_if_current_status

COPIES_SQL = f"""
    SELECT id, original_id FROM (
        SELECT id, status, caption,
            FIRST_VALUE(id) OVER same_picture AS original_id,
            FIRST_VALUE(caption) OVER same_picture AS original_caption
        FROM meme
        WHERE status IN ('ok', 'published')
          AND image_hash NOT IN (0, -1)
        WINDOW same_picture AS (
            PARTITION BY image_hash, type, language_code
            ORDER BY CASE WHEN status = 'published' THEN 0 ELSE 1 END, id
        )
    ) copies
    WHERE id != original_id AND status = 'ok'
      AND {same_caption_sql("caption", "original_caption")}
    ORDER BY id DESC
    LIMIT :limit
"""


async def merge(limit: int) -> dict[str, int]:
    rows = await fetch_all(text(COPIES_SQL), {"limit": limit})
    counts = {"found": len(rows), "merged": 0, "reactions_moved": 0}
    for row in rows:
        resolution = await resolve_duplicate_if_current_status(
            row["id"],
            row["original_id"],
            reason="image_hash_sweep",
            allowed_dupe_statuses={"ok"},
            prefer_canonical=True,  # skip when the original was hidden after the list was read
        )
        if resolution:
            logging.info("meme %s merged into %s", resolution.dupe_id, resolution.original_id)
            counts["merged"] += 1
            counts["reactions_moved"] += resolution.reactions_moved
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m scripts.admin.merge_image_hash_duplicates")
    parser.add_argument("--limit", type=int, default=20)
    logging.basicConfig(level=logging.INFO)
    print(json.dumps(asyncio.run(merge(parser.parse_args().limit))))

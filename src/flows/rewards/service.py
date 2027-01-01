from typing import TypedDict

from pydantic import TypeAdapter
from sqlalchemy import text

from src.database import fetch_all


class UploadedMeme(TypedDict):
    meme_id: int
    status: str
    type: str
    telegram_file_id: str
    author_id: int
    nickname: str | None
    nmemes_sent: int
    nlikes: int
    ndislikes: int


_UPLOADED_MEMES = TypeAdapter(list[UploadedMeme])


async def get_weekly_uploaded_memes(language_code: str) -> list[UploadedMeme]:
    select_statement = """
        SELECT
            M.id meme_id,
            M.status,
            M.type,
            M.telegram_file_id,
            S.added_by AS author_id,
            U.nickname,
            MS.nmemes_sent,
            MS.nlikes,
            MS.ndislikes
        FROM meme M
        LEFT JOIN meme_source S
            ON M.meme_source_id = S.id
        LEFT JOIN meme_stats MS
            ON M.id = MS.meme_id
        LEFT JOIN "user" U
            ON U.id = S.added_by
        WHERE S.type = 'user upload'
            AND M.status IN ('ok', 'published')
            AND M.created_at >= NOW() - INTERVAL '7 days'
            AND M.language_code = :language_code
            AND MS.nmemes_sent >= 10
    """
    params = {"language_code": language_code}
    return _UPLOADED_MEMES.validate_python(await fetch_all(text(select_statement), params))

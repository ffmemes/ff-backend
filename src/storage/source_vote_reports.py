from datetime import datetime, timedelta
from typing import TypedDict

from sqlalchemy import text
from telegram import Bot

from src.database import execute, fetch_one_as
from src.tgbot.constants import TELEGRAM_MODERATOR_CHAT_ID


class SourceReport(TypedDict):
    id: int
    url: str
    status: str
    memes_created: int
    ok_memes: int
    duplicate_memes: int
    ad_memes: int
    rejected_memes: int
    likes: int
    dislikes: int
    memes_more_likes: int
    memes_more_dislikes: int


async def post_source_report(bot: Bot, now: datetime) -> None:
    """Report once what a source gave since the vote let it in, at least 20 hours ago."""
    report = await fetch_one_as(
        text(
            """
            WITH source AS (
                SELECT id, url, status,
                    (data->'source_vote'->>'enabled_at')::timestamp AS enabled_at
                FROM meme_source
                WHERE data->'source_vote' ? 'enabled_at'
                  AND NOT data->'source_vote' ? 'report_sent_at'
                  AND (data->'source_vote'->>'enabled_at')::timestamp <= :enabled_before
                ORDER BY enabled_at
                LIMIT 1
            )
            SELECT
                source.id,
                source.url,
                source.status,
                COUNT(m.id) AS memes_created,
                COUNT(m.id) FILTER (WHERE m.status = 'ok') AS ok_memes,
                COUNT(m.id) FILTER (WHERE m.status = 'duplicate') AS duplicate_memes,
                COUNT(m.id) FILTER (WHERE m.status = 'ad') AS ad_memes,
                COUNT(m.id) FILTER (WHERE m.status = 'rejected') AS rejected_memes,
                COALESCE(SUM(ms.nlikes), 0) AS likes,
                COALESCE(SUM(ms.ndislikes), 0) AS dislikes,
                COUNT(m.id) FILTER (WHERE ms.nlikes > ms.ndislikes) AS memes_more_likes,
                COUNT(m.id) FILTER (WHERE ms.ndislikes > ms.nlikes) AS memes_more_dislikes
            FROM source
            LEFT JOIN meme m ON m.meme_source_id = source.id AND m.created_at >= source.enabled_at
            LEFT JOIN meme_stats ms ON ms.meme_id = m.id
            GROUP BY source.id, source.url, source.status
            """
        ),
        {"enabled_before": now - timedelta(hours=20)},
        row=SourceReport,
    )
    if report is None:
        return
    await bot.send_message(
        chat_id=TELEGRAM_MODERATOR_CHAT_ID,
        text=format_source_report(report),
        disable_web_page_preview=True,
    )
    await execute(
        text(
            """
            UPDATE meme_source
            SET updated_at = NOW(),
                data = jsonb_set(
                    data, '{source_vote,report_sent_at}', to_jsonb(CAST(:now AS text))
                )
            WHERE id = :id
            """
        ),
        {"id": report["id"], "now": now.isoformat()},
    )


def format_source_report(report: SourceReport) -> str:
    return (
        "Отчёт по источнику за первую неделю\n"
        "\n"
        f"Источник: {report['url']}\n"
        f"Статус источника: {report['status']}\n"
        f"Мемов создано: {report['memes_created']}\n"
        f"OK мемов в рекомендациях: {report['ok_memes']}\n"
        f"Лайков: {report['likes']}\n"
        f"Дизлайков: {report['dislikes']}\n"
        f"Мемов с лайков больше, чем дизлайков: {report['memes_more_likes']}\n"
        f"Мемов с дизлайков больше, чем лайков: {report['memes_more_dislikes']}\n"
        "Дубликаты / реклама / отклонено: "
        f"{report['duplicate_memes']} / {report['ad_memes']} / {report['rejected_memes']}"
    )

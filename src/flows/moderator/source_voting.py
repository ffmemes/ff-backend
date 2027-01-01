import logging
from datetime import UTC, datetime, timedelta

from prefect import flow
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from telegram.error import TelegramError

from src.database import (
    engine,
    execute,
    fetch_all_as,
    fetch_one_as,
    meme_source_candidate,
    meme_source_candidate_poll,
)
from src.flows.hooks import notify_telegram_on_failure
from src.flows.storage.memes import process_cached_telegram_source
from src.storage.constants import MemeSourceStatus
from src.storage.moderation import advance_meme_source
from src.storage.service import update_meme_source
from src.storage.source_vote_reports import post_source_report
from src.storage.source_voting import (
    POLL_COLUMNS,
    Candidate,
    Poll,
    VoteCounts,
    count_votes,
    dismiss_candidate,
    lock_poll,
    move_candidate,
    prepare_source,
    select_source_candidate,
)
from src.tgbot.bot import bot
from src.tgbot.constants import TELEGRAM_MODERATOR_CHAT_ID
from src.tgbot.senders.keyboards import source_candidate_vote_keyboard

SOURCE_VOTE_QUORUM = 3
SOURCE_VOTE_MIN_LIKES = 2
SOURCE_VOTE_LIKE_SHARE_THRESHOLD = 0.30
SOURCE_VOTE_WINDOW = timedelta(days=6)
OUTCOMES = {
    "passed": "Источник добавлен.",
    "rejected": "Источник отклонён.",
    "expired_no_quorum": "Недостаточно голосов. Автоматически не возвращаем.",
}

logger = logging.getLogger(__name__)


async def _enable_source(poll: Poll, source_id: int, counts: VoteCounts, now: datetime) -> None:
    advanced = await advance_meme_source(
        source_id,
        f"source-vote:{poll.id}",
        language_code="ru",
        status=MemeSourceStatus.PARSING_ENABLED,
    )
    await move_candidate(poll.candidate_id, source_id, "promoted")
    source_vote = {
        "poll_id": poll.id,
        "candidate_id": poll.candidate_id,
        "chat_id": poll.chat_id,
        "message_id": poll.message_id,
        "yes": counts.yes,
        "no": counts.no,
        "closed_at": now.isoformat(),
        "enabled_at": now.isoformat(),
    }
    data = {**(advanced["source"]["data"] or {}), "source_vote": source_vote}
    await update_meme_source(source_id, data=data)
    await process_cached_telegram_source(source_id)


async def close_source_poll(poll_id: int, now: datetime) -> str | None:
    """Count the votes, apply the result and return the text for the chat; None if not due."""
    async with engine.begin() as conn:
        poll = await lock_poll(conn, poll_id)
        if poll is None or poll.status != "open" or poll.closes_at > now:
            return None

        counts = await count_votes(conn, poll_id)
        source_id, enabled_source_id = poll.prepared_meme_source_id, None
        if counts.total < SOURCE_VOTE_QUORUM:
            status = "expired_no_quorum"
        elif (
            counts.yes >= SOURCE_VOTE_MIN_LIKES
            and counts.yes / counts.total > SOURCE_VOTE_LIKE_SHARE_THRESHOLD
        ):
            status = "passed"
            enabled_source_id = source_id
            if source_id is not None:
                await _enable_source(poll, source_id, counts, now)
        else:
            status = "rejected"
            reason = f"source_vote:{poll_id}"
            await dismiss_candidate(poll.candidate_id, source_id, f"source-vote:{poll_id}", reason)
        final_counts = {"yes": counts.yes, "no": counts.no, "total": counts.total}
        await conn.execute(
            meme_source_candidate_poll.update()
            .where(meme_source_candidate_poll.c.id == poll_id)
            .values(
                status=status,
                closed_at=now,
                result_meme_source_id=enabled_source_id,
                data={"final_counts": final_counts},
            )
        )
    return (
        f"{OUTCOMES[status]}\n\n"
        f"За: {counts.yes}\nПротив: {counts.no}\nВсего голосов: {counts.total}"
    )


async def _draft_poll(now: datetime) -> Poll | None:
    candidate = await select_source_candidate()
    if candidate is None:
        return None
    source_id = await prepare_source(candidate)
    if source_id is None:
        logger.warning("No vote today: source candidate %s is not usable", candidate["url"])
        return None
    draft = insert(meme_source_candidate_poll).values(
        candidate_id=candidate["id"],
        prepared_meme_source_id=source_id,
        chat_id=TELEGRAM_MODERATOR_CHAT_ID,
        status="draft",
        closes_at=now + SOURCE_VOTE_WINDOW,
    )
    return await fetch_one_as(draft.returning(*POLL_COLUMNS), {}, row=Poll)


async def _update_poll(poll_id: int, **columns: object) -> None:
    await execute(
        meme_source_candidate_poll.update()
        .where(meme_source_candidate_poll.c.id == poll_id)
        .where(meme_source_candidate_poll.c.status == "draft")
        .values(**columns)
    )


async def _open_poll(poll: Poll, now: datetime) -> None:
    if poll.prepared_meme_source_id is None:
        await _update_poll(poll.id, status="cancelled")
        return
    [candidate] = await fetch_all_as(
        select(meme_source_candidate).where(meme_source_candidate.c.id == poll.candidate_id),
        {},
        row=Candidate,
    )
    message = await bot.send_message(
        chat_id=TELEGRAM_MODERATOR_CHAT_ID,
        text=(
            "Добавляем новый источник мемов?\n\n"
            f"🔗 {candidate['url']}\n\n"
            f"Наши паблики пересылали мемы оттуда {candidate['times_forwarded']} раз.\n"
            "Откройте ссылку и проголосуйте ниже. Голосуем 6 дней.\n"
            "Голосование решит, начнем ли брать оттуда мемы на постоянке."
        ),
        reply_markup=source_candidate_vote_keyboard(poll.id),
        disable_web_page_preview=True,
    )
    try:
        await bot.pin_chat_message(
            chat_id=TELEGRAM_MODERATOR_CHAT_ID,
            message_id=message.message_id,
            disable_notification=True,
        )
    except TelegramError:
        logger.warning("Could not pin source poll %s", poll.id, exc_info=True)
    await _update_poll(
        poll.id,
        message_id=message.message_id,
        opened_at=now,
        closes_at=now + SOURCE_VOTE_WINDOW,
        status="open",
    )


@flow(
    name="Daily Moderator Source Voting",
    description="Advance the moderator-chat daily source voting cycle",
    retries=1,
    retry_delay_seconds=60,
    timeout_seconds=600,
    on_failure=[notify_telegram_on_failure],
)
async def daily_moderator_source_voting() -> None:
    """Report on the last added source, close the due poll and open the next one."""
    now = datetime.now(UTC).replace(tzinfo=None)
    await post_source_report(bot, now)

    polls = meme_source_candidate_poll
    poll = await fetch_one_as(
        select(*POLL_COLUMNS).where(polls.c.status.in_(("draft", "open"))), {}, row=Poll
    )
    if poll is not None and poll.status == "open":
        result = await close_source_poll(poll.id, now)
        if result is None:
            return
        await bot.edit_message_text(
            chat_id=poll.chat_id,
            message_id=poll.message_id,
            text=result,
            disable_web_page_preview=True,
        )
        poll = None
    poll = poll or await _draft_poll(now)
    if poll is not None:
        await _open_poll(poll, now)

from telegram import Update
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from src.storage.source_voting import (
    VoteRecorded,
    VoteRefused,
    record_source_candidate_vote,
)
from src.tgbot.handlers.moderator.meme_source import meme_source_admin_pipeline
from src.tgbot.handlers.moderator.permissions import get_moderator_user_info
from src.tgbot.logs import log
from src.tgbot.repo.meme_sources import (
    dismiss_source_candidate,
    get_source_candidate_by_id,
    list_pending_source_candidates,
    promote_source_candidate,
)
from src.tgbot.senders.keyboards import (
    source_candidate_actions_keyboard,
    source_candidate_vote_keyboard,
)

_LIST_LIMIT = 20
_VOTE_REFUSALS = {
    "closed": "Голосование уже закрыто",
    "wrong_chat": "Это голосование работает только в модераторском чате",
    "not_found": "Не удалось учесть голос",
    "invalid_vote": "Не удалось учесть голос",
}


def _format_candidate_line(candidate: dict[str, object]) -> str:
    return f"#{candidate['id']} • {candidate['url']} • forwarded ×{candidate['times_forwarded']}"


async def handle_discovered_sources_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    message, user = update.message, update.effective_user
    if message is None or user is None:
        return
    if await get_moderator_user_info(user.id) is None:
        await message.reply_text("Only moderators can list source candidates.")
        return

    candidates = await list_pending_source_candidates(limit=_LIST_LIMIT)
    if not candidates:
        await message.reply_text("No discovered TG source candidates pending.")
        return

    await message.reply_text(
        f"Top {len(candidates)} discovered TG source candidates "
        "(promote to enter moderation pipeline)."
    )
    for candidate in candidates:
        await message.reply_text(
            _format_candidate_line(candidate),
            reply_markup=source_candidate_actions_keyboard(candidate["id"]),
            disable_web_page_preview=True,
        )


async def handle_source_candidate_action(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    query, user = update.callback_query, update.effective_user
    if query is None or query.data is None or user is None:
        return
    if await get_moderator_user_info(user.id) is None:
        await query.answer("🤷‍♀️ Only moderators can act on source candidates 🤷‍♂️")
        return

    args = query.data.split(":")
    candidate_id, action = int(args[1]), args[2]

    candidate = await get_source_candidate_by_id(candidate_id)
    if candidate is None:
        await query.answer("Candidate not found")
        return
    if candidate["status"] != "discovered":
        await query.answer(f"Already {candidate['status']}; nothing to do.")
        return

    label = f"SourceCandidate #{candidate_id} {candidate['url']}"
    if action == "dismiss":
        await dismiss_source_candidate(candidate_id, reason=f"by:{user.id}")
        await log(f"🗑 {label}: dismissed (by {user.id})", context.bot)
        await query.answer("Dismissed.")
        await query.edit_message_text(
            f"~~{_format_candidate_line(candidate)}~~ — dismissed",
            parse_mode=None,
        )
    elif action == "promote":
        source = await promote_source_candidate(
            candidate_id=candidate_id,
            added_by_user_id=user.id,
        )
        if source is None:
            await query.answer("Promotion failed.")
            return
        await log(
            f"✅ {label}: promoted to MemeSource {source['id']} (by {user.id})",
            context.bot,
        )
        await query.answer("Promoted to in_moderation.")
        await query.edit_message_text(f"✅ {candidate['url']} → MemeSource #{source['id']}")
        await meme_source_admin_pipeline(source, update)


async def handle_source_candidate_vote(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    query = update.callback_query
    if query is None or update.effective_user is None or update.effective_chat is None:
        return

    _, poll_id, vote = query.data.split(":")
    match await record_source_candidate_vote(
        poll_id=int(poll_id),
        user_id=update.effective_user.id,
        vote=int(vote),
        chat_id=update.effective_chat.id,
    ):
        case VoteRecorded(counts=counts, changed=changed):
            await query.answer("Голос изменен" if changed else "Голос учтен")
            try:
                await query.edit_message_reply_markup(
                    reply_markup=source_candidate_vote_keyboard(
                        int(poll_id),
                        yes_count=counts.yes,
                        no_count=counts.no,
                    )
                )
            except BadRequest as e:
                if "Message is not modified" not in str(e):
                    raise
        case VoteRefused(reason=reason):
            await query.answer(_VOTE_REFUSALS[reason])

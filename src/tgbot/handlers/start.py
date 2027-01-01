import asyncio

from telegram import Bot, Update, User
from telegram.ext import ContextTypes

from src.recommendations.meme_queue import clear_meme_queue_for_user
from src.storage.schemas import MemeData
from src.tgbot.handlers.deep_link import handle_invited_user, handle_shared_meme_reward
from src.tgbot.handlers.language import (
    SUPPORTED_MEME_LANGUAGES,
    app_language_has_no_memes,
    init_user_languages_from_tg_user,
    resolve_onboarding_auto_language,
    send_onboarding_language_picker,
)
from src.tgbot.handlers.onboarding import send_first_meme
from src.tgbot.handlers.treasury.commands import handle_show_kitchen
from src.tgbot.logs import log
from src.tgbot.repo.deep_links import log_user_deep_link
from src.tgbot.repo.languages import (
    add_user_languages,
    get_user_languages,
    set_user_languages_exclusive,
)
from src.tgbot.repo.memes import get_shareable_meme_by_id
from src.tgbot.repo.users import create_or_update_user, get_tg_user_by_id, save_tg_user
from src.tgbot.senders.meme import send_meme_to_user
from src.tgbot.senders.next_message import next_message
from src.tgbot.sharing import (
    MEME_REACTION_CONTEXT_ONBOARD,
    MemeShareDeepLink,
    parse_meme_share_deep_link,
)
from src.tgbot.user_info import update_user_info_cache

BLOCKED_ACQUISITION_CHANNELS = frozenset({"likefollowbot"})


async def save_user_data(tg_user: User, deep_link: str | None) -> tuple[dict[str, object], bool]:
    """The first share link a user came by is never overwritten."""
    known = await get_tg_user_by_id(tg_user.id)
    came_by_share = known is not None and parse_meme_share_deep_link(known["deep_link"])
    await save_tg_user(
        id=tg_user.id,
        username=tg_user.username,
        first_name=tg_user.first_name,
        last_name=tg_user.last_name,
        is_premium=tg_user.is_premium,
        language_code=tg_user.language_code,
        deep_link=None if came_by_share else deep_link,
    )
    return await create_or_update_user(id=tg_user.id)


async def log_start_event(
    update,
    user_info,
    deep_link,
    language_code,
    bot: Bot,
    is_new: bool,
):
    user = update.effective_user
    text = (
        f"👋 {user.name}/#{user.id}\n"
        f"type:{user_info['type']}, ref:{deep_link}, lang:{language_code}, new: {is_new}"
    )
    return asyncio.create_task(log(text, bot))


async def _add_meme_language_from_share_click(user_id: int, language_code: str | None) -> None:
    if language_code and language_code not in await get_user_languages(user_id):
        await add_user_languages(user_id, [language_code])
        await clear_meme_queue_for_user(user_id)
        await update_user_info_cache(user_id)


async def _send_shared_meme_from_deep_link(
    bot: Bot, user_id: int, share: MemeShareDeepLink, reaction_context: str | None
) -> bool:
    meme = await get_shareable_meme_by_id(share.meme_id)
    if meme is None:
        return False
    await _add_meme_language_from_share_click(user_id, meme["language_code"])
    await send_meme_to_user(bot, user_id, MemeData(**meme), reaction_context=reaction_context)
    return True


async def _choose_missing_language(tg_user: User, *, created: bool) -> tuple[bool, bool]:
    """Returns (the language is a guess, ask for it)."""
    user_id = tg_user.id
    if SUPPORTED_MEME_LANGUAGES.keys() & await get_user_languages(user_id):
        return False, False
    if not created:
        await init_user_languages_from_tg_user(tg_user)
        if await get_user_languages(user_id):
            return False, False
    language = resolve_onboarding_auto_language(tg_user)
    await set_user_languages_exclusive(user_id, [language or "en"])
    await update_user_info_cache(user_id)
    return language is None, language is None or app_language_has_no_memes(tg_user)


async def handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Everything above the kitchen branch runs for every /start, or a branch that returns early
    leaves users without it: docs/adr/0035-start-side-effects.md.
    """
    tg_user, bot = update.effective_user, context.bot
    assert tg_user is not None
    user_id = tg_user.id
    language_code = tg_user.language_code
    deep_link = context.args[0] if context.args else None
    share = parse_meme_share_deep_link(deep_link)

    is_blocked = deep_link in BLOCKED_ACQUISITION_CHANNELS or (deep_link or "").startswith("tapps")
    if is_blocked and await get_tg_user_by_id(user_id) is None:
        return

    _user, created = await save_user_data(tg_user, deep_link)
    user_info = await update_user_info_cache(user_id)
    await log_user_deep_link(user_id, deep_link)
    await log_start_event(update, user_info, deep_link, language_code, context.bot, created)

    is_guess, offer_language_picker = await _choose_missing_language(tg_user, created=created)
    if deep_link == "kitchen":
        await handle_show_kitchen(update, context)
        return

    shared_meme_sent = share is not None and await _send_shared_meme_from_deep_link(
        bot, user_id, share, reaction_context=MEME_REACTION_CONTEXT_ONBOARD if created else None
    )
    if not created:
        if not shared_meme_sent:
            await next_message(bot, user_id, prev_update=update)
        if share:
            await handle_shared_meme_reward(bot, user_id, share)
        return

    if share:
        await handle_invited_user(user_id, tg_user.name, share)
    if not shared_meme_sent:
        await send_first_meme(update, bot)
        if offer_language_picker:
            await send_onboarding_language_picker(update)
    elif is_guess:
        languages = set(await get_user_languages(user_id)) - {"en"}
        if SUPPORTED_MEME_LANGUAGES.keys() & languages:
            await set_user_languages_exclusive(user_id, list(languages))
            await update_user_info_cache(user_id)

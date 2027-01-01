import logging
import sys

import httpx
from telegram import Update
from telegram.ext import (
    AIORateLimiter,
    Application,
    CallbackQueryHandler,
    ChatMemberHandler,
    ChosenInlineResultHandler,
    CommandHandler,
    InlineQueryHandler,
    MessageHandler,
    TypeHandler,
    filters,
)
from telegram.request import HTTPXRequest

from src.config import settings
from src.observability.sentry import telegram_update_scope
from src.tgbot.commands_catalog import sync_bot_commands
from src.tgbot.constants import (
    LANG_SETTINGS_END_CALLBACK_DATA,
    LANG_SETTINGS_LANG_CHANGE_CALLBACK_PATTERN,
    MEME_BUTTON_CALLBACK_DATA_REGEXP,
    ONBOARDING_LANG_CALLBACK_REGEXP,
    POPUP_BUTTON_CALLBACK_DATA_REGEXP,
    TELEGRAM_CHANNEL_RU_CHAT_ID,
    TELEGRAM_FEEDBACK_CHAT_ID,
    TELEGRAM_MODERATOR_CHAT_ID,
)
from src.tgbot.handlers import (
    broken,
    error,
    inline_share,
    language,
    popup,
    reaction,
    start,
)
from src.tgbot.handlers.admin.broadcast_text import (
    handle_broadcast_text_ru,
    handle_broadcast_text_ru_trigger,
)
from src.tgbot.handlers.admin.forward_channel import handle_forwarded_from_tgchannelru
from src.tgbot.handlers.admin.promote_moderator import handle_promote_moderator
from src.tgbot.handlers.admin.user_info import (
    DELETE_USER_DATA_CONFIRMATION_CALLBACK,
    delete_user_data,
    delete_user_data_confirmation_page,
    handle_show_user_info,
)
from src.tgbot.handlers.chat.chat import handle_group_message
from src.tgbot.handlers.chat.chat_member import handle_chat_member_update
from src.tgbot.handlers.chat.feedback import (
    handle_feedback_message,
    handle_feedback_reply,
)
from src.tgbot.handlers.chat.group_meme_reaction import (
    CHAT_MEME_REACTION_CALLBACK_PATTERN,
    handle_chat_meme_reaction,
)
from src.tgbot.handlers.help import handle_help, handle_last
from src.tgbot.handlers.moderator.registry import add_moderator_handlers
from src.tgbot.handlers.private_message_log import log_private_inbound_message
from src.tgbot.handlers.stats.stats import handle_stats
from src.tgbot.handlers.treasury.commands import (
    handle_change_nickname,
    handle_show_balance,
    handle_show_kitchen,
    handle_show_leaderbaord,
)
from src.tgbot.handlers.upload import moderation, stats, upload_meme
from src.tgbot.handlers.user_action_log import log_user_action
from src.tgbot.update_lock import acquire_update_user_lock, release_update_user_lock

application: Application = None  # type: ignore

PRIVATE_MESSAGE = filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE
MEDIA = filters.PHOTO | filters.VIDEO | filters.ANIMATION


def add_handlers(application: Application) -> None:
    """Order in group 0 decides who gets an update: the last two continue the feed on the rest."""
    application.add_handler(TypeHandler(Update, log_user_action, block=False), group=-2)
    application.add_handler(MessageHandler(PRIVATE_MESSAGE, log_private_inbound_message), group=-1)
    application.add_handlers(
        [
            CommandHandler("start", start.handle_start, PRIVATE_MESSAGE),
            CommandHandler(["last", "previous", "prev"], handle_last, PRIVATE_MESSAGE),
            CommandHandler("help", handle_help, PRIVATE_MESSAGE),
            CommandHandler("lang", language.handle_language_settings, PRIVATE_MESSAGE),
            CallbackQueryHandler(
                language.handle_language_settings_button,
                LANG_SETTINGS_LANG_CHANGE_CALLBACK_PATTERN,
            ),
            CallbackQueryHandler(
                language.handle_language_settings_end, LANG_SETTINGS_END_CALLBACK_DATA
            ),
            CallbackQueryHandler(
                language.handle_onboarding_language_selected, ONBOARDING_LANG_CALLBACK_REGEXP
            ),
            MessageHandler(
                filters.ChatType.PRIVATE & filters.Regex(r"^(\/c |\/chat|\/с)"),
                handle_feedback_message,
            ),
            MessageHandler(
                filters.Chat(TELEGRAM_FEEDBACK_CHAT_ID) & filters.REPLY, handle_feedback_reply
            ),
            CommandHandler(["b", "balance"], handle_show_balance, PRIVATE_MESSAGE),
            CommandHandler(["kitchen"], handle_show_kitchen, PRIVATE_MESSAGE),
            CommandHandler(["leaderboard", "l"], handle_show_leaderbaord, PRIVATE_MESSAGE),
            CommandHandler(["nickname"], handle_change_nickname, PRIVATE_MESSAGE),
            CommandHandler("stats", handle_stats, PRIVATE_MESSAGE),
            CallbackQueryHandler(reaction.handle_reaction, MEME_BUTTON_CALLBACK_DATA_REGEXP),
            CallbackQueryHandler(popup.handle_popup_button, POPUP_BUTTON_CALLBACK_DATA_REGEXP),
            MessageHandler(
                filters.ChatType.PRIVATE
                & filters.ForwardedFrom(chat_id=TELEGRAM_CHANNEL_RU_CHAT_ID),
                handle_forwarded_from_tgchannelru,
            ),
            CommandHandler("promotemod", handle_promote_moderator, PRIVATE_MESSAGE),
        ]
    )
    add_moderator_handlers(application)
    application.add_handlers(
        [
            CommandHandler("broadcastru", handle_broadcast_text_ru, PRIVATE_MESSAGE),
            CommandHandler("broadcastru1", handle_broadcast_text_ru_trigger, PRIVATE_MESSAGE),
            CallbackQueryHandler(handle_chat_meme_reaction, CHAT_MEME_REACTION_CALLBACK_PATTERN),
            MessageHandler(
                filters.ChatType.GROUPS & filters.UpdateType.MESSAGE, handle_group_message
            ),
            MessageHandler(filters.ChatType.PRIVATE & MEDIA, upload_meme.handle_message_with_meme),
            CallbackQueryHandler(
                upload_meme.handle_rules_accepted_callback,
                upload_meme.RULES_ACCEPTED_CALLBACK_DATA_REGEXP,
            ),
            CallbackQueryHandler(
                upload_meme.handle_meme_upload_lang_other,
                upload_meme.LANGUAGE_SELECTED_OTHER_CALLBACK_DATA_REGEXP,
            ),
            CallbackQueryHandler(
                upload_meme.handle_meme_upload_lang_selected,
                upload_meme.LANGUAGE_SELECTED_CALLBACK_DATA_REGEXP,
            ),
            CallbackQueryHandler(
                moderation.handle_uploaded_meme_review_button,
                moderation.UPLOADED_MEME_REVIEW_CALLBACK_DATA_REGEXP,
            ),
            CommandHandler("uploads", stats.handle_uploaded_memes_stats, PRIVATE_MESSAGE),
            MessageHandler(
                filters.Chat([TELEGRAM_MODERATOR_CHAT_ID]) & filters.UpdateType.MESSAGE & MEDIA,
                upload_meme.handle_message_with_meme,
            ),
            ChatMemberHandler(handle_chat_member_update, ChatMemberHandler.MY_CHAT_MEMBER),
            InlineQueryHandler(inline_share.handle_inline_share_query),
            ChosenInlineResultHandler(inline_share.handle_inline_share_chosen),
            MessageHandler(filters.ChatType.PRIVATE & filters.Regex("^(@)"), handle_show_user_info),
            CommandHandler("delete", delete_user_data_confirmation_page, PRIVATE_MESSAGE),
            CallbackQueryHandler(delete_user_data, DELETE_USER_DATA_CONFIRMATION_CALLBACK),
            CallbackQueryHandler(broken.handle_broken_callback_query, "^"),
            MessageHandler(PRIVATE_MESSAGE & filters.TEXT, start.handle_start),
        ]
    )
    application.add_error_handler(error.send_stacktrace_to_tg_chat, block=False)


async def process_event(payload: dict) -> None:
    """One user's updates run one at a time across workers; unlocked if Redis fails.
    Inline queries only read and log, and expire in ~10 s, so they never wait for the feed lock.
    """
    update = Update.de_json(payload, application.bot)
    lock = None
    with telegram_update_scope(update):
        try:
            user = update.effective_user
            if user and not (update.inline_query or update.chosen_inline_result):
                try:
                    lock = await acquire_update_user_lock(user.id)
                except Exception:
                    logging.warning(
                        "Failed to acquire Telegram update lock for user %s; processing unlocked",
                        user.id,
                        exc_info=True,
                    )
            await application.process_update(update)
        except Exception as e:
            cb = f" cb={update.callback_query.data}" if update.callback_query else ""
            sys.stderr.write(f"[process_event] UNHANDLED ERROR{cb}: {e}\n")
            sys.stderr.flush()
            raise
        finally:
            try:
                await release_update_user_lock(lock)
            except Exception:
                logging.warning("Failed to release Telegram update lock", exc_info=True)


async def _post_init(application: Application) -> None:
    await sync_bot_commands(application.bot)


TELEGRAM_POOL_SIZE = 256
TELEGRAM_KEEPALIVE_SECONDS = 50


def setup_application(is_webhook: bool = False) -> Application:
    """httpx drops an idle connection after 5 s and most taps then pay for a new one (48 ms
    instead of 15). Telegram keeps idle connections for at least 55 s, so stay below that.
    """
    application_builder = Application.builder().token(settings.TELEGRAM_BOT_TOKEN)
    application_builder.rate_limiter(AIORateLimiter(max_retries=10))
    application_builder.post_init(_post_init)

    if is_webhook:
        application_builder.updater(None)

    application_builder.request(
        HTTPXRequest(
            connection_pool_size=TELEGRAM_POOL_SIZE,
            connect_timeout=10,
            read_timeout=10,
            write_timeout=10,
            httpx_kwargs={
                "limits": httpx.Limits(
                    max_connections=TELEGRAM_POOL_SIZE,
                    keepalive_expiry=TELEGRAM_KEEPALIVE_SECONDS,
                )
            },
        )
    )

    application = application_builder.build()
    add_handlers(application)

    return application


def run_polling(application: Application) -> None:
    application.run_polling(
        allowed_updates=Update.ALL_TYPES,
        timeout=60,
        read_timeout=30,
        connect_timeout=30,
        write_timeout=30,
    )

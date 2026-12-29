import logging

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
    MEME_QUEUE_IS_EMPTY_ALERT_CALLBACK_DATA,
    ONBOARDING_LANG_CALLBACK_REGEXP,
    POPUP_BUTTON_CALLBACK_DATA_REGEXP,
    TELEGRAM_CHANNEL_RU_CHAT_ID,
    TELEGRAM_FEEDBACK_CHAT_ID,
    TELEGRAM_MODERATOR_CHAT_ID,
)
from src.tgbot.handlers import (
    alerts,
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


def _get_update_user_id(update: Update) -> int | None:
    if update.effective_user is None:
        return None
    return update.effective_user.id


def add_handlers(application: Application) -> None:
    # Analytics: every user action goes to user_action, without delaying the real handler.
    application.add_handler(TypeHandler(Update, log_user_action, block=False), group=-2)

    # Analytics: persist all private DMs (incl. slash commands) into message_tg.
    # PTB runs each handler group independently; group -1 does not block group 0.
    application.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
            log_private_inbound_message,
        ),
        group=-1,
    )

    application.add_handler(
        CommandHandler(
            "start",
            start.handle_start,
            filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
        )
    )

    ###################
    # re-show previous meme + help catalog
    # /last is first in set_my_commands (see commands_catalog).
    application.add_handler(
        CommandHandler(
            ["last", "previous", "prev"],
            handle_last,
            filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
        )
    )
    application.add_handler(
        CommandHandler(
            "help",
            handle_help,
            filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
        )
    )

    ###################
    # language settings
    application.add_handler(
        CommandHandler(
            "lang",
            language.handle_language_settings,
            filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            language.handle_language_settings_button,
            pattern=LANG_SETTINGS_LANG_CHANGE_CALLBACK_PATTERN,
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            language.handle_language_settings_end,
            pattern=LANG_SETTINGS_END_CALLBACK_DATA,
        )
    )

    # New-user single-language onboarding picker
    application.add_handler(
        CallbackQueryHandler(
            language.handle_onboarding_language_selected,
            pattern=ONBOARDING_LANG_CALLBACK_REGEXP,
        )
    )

    ###################
    # user feedback & responses
    application.add_handler(
        MessageHandler(
            filters=filters.ChatType.PRIVATE & filters.Regex(r"^(\/c |\/chat|\/с)"),
            callback=handle_feedback_message,
        )
    )

    application.add_handler(
        MessageHandler(
            filters=filters.Chat(TELEGRAM_FEEDBACK_CHAT_ID) & filters.REPLY,
            callback=handle_feedback_reply,
        )
    )

    ###################
    # treasury-related commands

    # show balance
    application.add_handler(
        CommandHandler(
            ["b", "balance"],
            handle_show_balance,
            filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
        )
    )

    # show kitchen
    application.add_handler(
        CommandHandler(
            ["kitchen"],
            handle_show_kitchen,
            filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
        )
    )

    # show leaderboard
    application.add_handler(
        CommandHandler(
            ["leaderboard", "l"],
            handle_show_leaderbaord,
            filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
        )
    )

    # change nickname
    application.add_handler(
        CommandHandler(
            ["nickname"],
            handle_change_nickname,
            filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
        )
    )

    ####################
    # user stats
    application.add_handler(
        CommandHandler(
            "stats",
            handle_stats,
            filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
        )
    )

    ############## meme reaction
    application.add_handler(
        CallbackQueryHandler(
            reaction.handle_reaction,
            pattern=MEME_BUTTON_CALLBACK_DATA_REGEXP,
        )
    )

    ############## popup reaction
    application.add_handler(
        CallbackQueryHandler(
            popup.handle_popup_button,
            pattern=POPUP_BUTTON_CALLBACK_DATA_REGEXP,
        )
    )

    ############## admin
    application.add_handler(
        MessageHandler(
            filters=filters.ChatType.PRIVATE
            & filters.ForwardedFrom(chat_id=TELEGRAM_CHANNEL_RU_CHAT_ID),
            callback=handle_forwarded_from_tgchannelru,
        )
    )

    application.add_handler(
        CommandHandler(
            "promotemod",
            handle_promote_moderator,
            filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
        )
    )

    add_moderator_handlers(application)

    ######################
    # broadcast texts
    application.add_handlers(
        [
            CommandHandler(
                "broadcastru",
                handle_broadcast_text_ru,
                filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
            ),
            CommandHandler(
                "broadcastru1",
                handle_broadcast_text_ru_trigger,
                filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
            ),
        ]
    )

    ######################
    # chat meme reactions (like/dislike buttons in groups)
    application.add_handler(
        CallbackQueryHandler(
            handle_chat_meme_reaction,
            pattern=CHAT_MEME_REACTION_CALLBACK_PATTERN,
        )
    )

    ######################
    # handle all group messages (persist + reactions)
    application.add_handler(
        MessageHandler(
            filters=filters.ChatType.GROUPS & filters.UpdateType.MESSAGE,
            callback=handle_group_message,
        )
    )

    ######################
    # meme upload by a user
    application.add_handlers(
        [
            MessageHandler(
                filters=filters.ChatType.PRIVATE  # & filters.PHOTO,
                & (filters.PHOTO | filters.VIDEO | filters.ANIMATION),
                callback=upload_meme.handle_message_with_meme,
            ),
            CallbackQueryHandler(
                upload_meme.handle_rules_accepted_callback,
                pattern=upload_meme.RULES_ACCEPTED_CALLBACK_DATA_REGEXP,
            ),
            CallbackQueryHandler(
                upload_meme.handle_meme_upload_lang_other,
                pattern=upload_meme.LANGUAGE_SELECTED_OTHER_CALLBACK_DATA_REGEXP,
            ),
            CallbackQueryHandler(
                upload_meme.handle_meme_upload_lang_selected,
                pattern=upload_meme.LANGUAGE_SELECTED_CALLBACK_DATA_REGEXP,
            ),
            CallbackQueryHandler(
                moderation.handle_uploaded_meme_review_button,
                pattern=moderation.UPLOADED_MEME_REVIEW_CALLBACK_DATA_REGEXP,
            ),
            CommandHandler(
                "uploads",
                stats.handle_uploaded_memes_stats,
                filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
            ),
        ]
    )

    application.add_handler(
        MessageHandler(
            filters=filters.Chat([TELEGRAM_MODERATOR_CHAT_ID])
            & filters.UpdateType.MESSAGE
            & (filters.PHOTO | filters.VIDEO | filters.ANIMATION),
            callback=upload_meme.handle_message_with_meme,
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            alerts.handle_empty_meme_queue_alert,
            pattern=MEME_QUEUE_IS_EMPTY_ALERT_CALLBACK_DATA,
        )
    )

    # user blocked bot or bot was added to a chat
    application.add_handler(
        ChatMemberHandler(handle_chat_member_update, ChatMemberHandler.MY_CHAT_MEMBER)
    )

    # share button sends the meme itself (works even with INLINE_SHARE_ENABLED off)
    application.add_handler(InlineQueryHandler(inline_share.handle_inline_share_query))
    application.add_handler(ChosenInlineResultHandler(inline_share.handle_inline_share_chosen))

    application.add_error_handler(error.send_stacktrace_to_tg_chat, block=False)

    # show user info
    application.add_handler(
        MessageHandler(
            filters=filters.ChatType.PRIVATE & filters.Regex("^(@)"),
            callback=handle_show_user_info,
        )
    )

    # delete user data
    application.add_handlers(
        [
            CommandHandler(
                "delete",
                delete_user_data_confirmation_page,
                filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE,
            ),
            CallbackQueryHandler(
                delete_user_data,
                pattern=DELETE_USER_DATA_CONFIRMATION_CALLBACK,
            ),
        ]
    )

    # Last in group 0: any unmatched text or button continues the feed, as /start does.
    application.add_handler(CallbackQueryHandler(broken.handle_broken_callback_query, pattern="^"))
    application.add_handler(
        MessageHandler(
            filters=filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE & filters.TEXT,
            callback=start.handle_start,
        )
    )


async def process_event(payload: dict) -> None:
    update = Update.de_json(payload, application.bot)

    # TODO: try await application.update_queue.put(update)
    # https://github.com/python-telegram-bot/python-telegram-bot/wiki/Webhooks#custom-solution

    lock = None
    with telegram_update_scope(update):
        try:
            user_id = _get_update_user_id(update)
            # Inline share updates only read and log; queuing them behind the feed lock
            # can outlive the inline query's ~10 s lifetime.
            if update.inline_query or update.chosen_inline_result:
                user_id = None
            if user_id is not None:
                try:
                    # FastAPI runs webhook background tasks concurrently across Gunicorn workers.
                    # Keep one user's handler chain serialized so double taps/retries don't overlap
                    # DB-heavy reaction and next-message operations.
                    lock = await acquire_update_user_lock(user_id)
                except Exception:  # noqa: BLE001
                    logging.warning(
                        "Failed to acquire Telegram update lock for user %s; processing unlocked",
                        user_id,
                        exc_info=True,
                    )

            await application.process_update(update)
        except Exception as e:
            import sys

            cb = ""
            if update.callback_query:
                cb = f" cb={update.callback_query.data}"
            sys.stderr.write(f"[process_event] UNHANDLED ERROR{cb}: {e}\n")
            sys.stderr.flush()
            raise
        finally:
            try:
                await release_update_user_lock(lock)
            except Exception:  # noqa: BLE001
                logging.warning("Failed to release Telegram update lock", exc_info=True)


async def setup_webhook(application: Application) -> None:
    await application.bot.set_webhook(
        "https://" + settings.SITE_DOMAIN + "/tgbot/webhook",
        secret_token=settings.TELEGRAM_BOT_WEBHOOK_SECRET,
        allowed_updates=Update.ALL_TYPES,
    )
    await application.start()


async def _post_init(application: Application) -> None:
    await sync_bot_commands(application.bot)


TELEGRAM_POOL_SIZE = 256
# httpx drops an idle connection after 5 s, so most taps paid for a new one: 48 ms instead of 15,
# sometimes over 1 s. Telegram keeps idle connections for at least 55 s; stay below that.
TELEGRAM_KEEPALIVE_SECONDS = 50


def setup_application(is_webhook: bool = False) -> Application:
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

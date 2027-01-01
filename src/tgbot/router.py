import secrets

from fastapi import APIRouter, BackgroundTasks, Depends, Header, status

from src.config import settings
from src.exceptions import PermissionDenied
from src.tgbot.app import process_event
from src.tgbot.utils import has_callback_button, is_skip_callback, remove_buttons_with_callback

router = APIRouter()


async def validate_webhook_secret(
    x_telegram_bot_api_secret_token: str | None = Header(None),
) -> None:
    """Fail closed: an unset secret must not let header-less requests through."""
    expected = settings.TELEGRAM_BOT_WEBHOOK_SECRET
    token = x_telegram_bot_api_secret_token
    if not (expected and token and secrets.compare_digest(token, expected)):
        raise PermissionDenied()


@router.post(
    "/webhook",
    dependencies=[Depends(validate_webhook_secret)],
    status_code=status.HTTP_200_OK,
    include_in_schema=False,
)
async def tgbot_webhook_events(
    payload: dict,
    worker: BackgroundTasks,
) -> dict:
    """Telegram runs one Bot API method from the reply, with no extra round trip. A skipped meme
    is replaced whole, so its buttons stay; a late tap may find the next meme's buttons here.
    """
    worker.add_task(process_event, payload)

    if query := payload.get("callback_query"):
        if is_skip_callback(query.get("data")):
            return {"method": "answerCallbackQuery", "callback_query_id": query["id"]}

        message = query.get("message", {})
        if has_callback_button(message.get("reply_markup"), query.get("data")):
            return {
                "method": "editMessageReplyMarkup",
                "chat_id": message["chat"]["id"],
                "message_id": message["message_id"],
                "reply_markup": remove_buttons_with_callback(message["reply_markup"]),
            }

    return {"ok:": True}

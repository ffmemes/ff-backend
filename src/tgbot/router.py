from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    status,
)

from src.tgbot.app import process_event
from src.tgbot.dependencies import validate_webhook_secret
from src.tgbot.utils import has_callback_button, is_skip_callback, remove_buttons_with_callback

router = APIRouter()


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
    worker.add_task(process_event, payload)

    # Telegram runs one Bot API method from the webhook reply, with no extra round trip.
    if query := payload.get("callback_query"):
        # A skipped meme is replaced whole. Editing its buttons first would delay the next meme.
        if is_skip_callback(query.get("data")):
            return {"method": "answerCallbackQuery", "callback_query_id": query["id"]}

        message = query.get("message", {})
        # A late tap can arrive after a skip has put the next meme, with its own buttons, here.
        if has_callback_button(message.get("reply_markup"), query.get("data")):
            return {
                "method": "editMessageReplyMarkup",
                "chat_id": message["chat"]["id"],
                "message_id": message["message_id"],
                "reply_markup": remove_buttons_with_callback(message["reply_markup"]),
            }

    return {
        "ok:": True,
    }

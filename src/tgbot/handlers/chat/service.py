import logging

from sqlalchemy import func, update
from sqlalchemy.dialects.postgresql import insert
from telegram import (
    Chat,
    Message,
    MessageOriginChannel,
    MessageOriginChat,
    MessageOriginUser,
)

from src.database import (
    execute,
    message_tg,
    telegram_chat,
)

logger = logging.getLogger(__name__)


async def upsert_telegram_chat(chat: Chat, *, bot_joined: bool = False) -> None:
    fields: dict[str, object] = {"type": chat.type, "title": chat.title, "username": chat.username}
    if bot_joined:
        fields |= {"bot_status": "member", "bot_joined_at": func.now(), "updated_at": func.now()}
    query = (
        insert(telegram_chat)
        .values(id=chat.id, **fields)
        .on_conflict_do_update(index_elements=["id"], set_={**fields, "updated_at": func.now()})
    )
    await execute(query)


async def update_telegram_chat_bot_left(chat_id: int) -> None:
    query = (
        update(telegram_chat)
        .where(telegram_chat.c.id == chat_id)
        .values(
            bot_status="left",
            bot_left_at=func.now(),
            updated_at=func.now(),
        )
    )
    await execute(query)


def _extract_media(msg: Message) -> tuple[str | None, str | None]:
    """The media type and the file_id of its best quality."""
    if msg.photo:
        return "photo", msg.photo[-1].file_id
    for kind in ("video", "animation", "document", "sticker", "voice", "video_note"):
        media = getattr(msg, kind)
        if media:
            return kind, media.file_id
    return None, None


def _extract_forward(msg: Message) -> tuple[int | None, int | None, int | None]:
    """(chat_id, message_id, user_id) of the origin; a hidden user leaves no id."""
    match msg.forward_origin:
        case MessageOriginUser(sender_user=sender):
            return None, None, sender.id
        case MessageOriginChat(sender_chat=chat):
            return chat.id, None, None
        case MessageOriginChannel(chat=chat, message_id=message_id):
            return chat.id, message_id, None
        case _:
            return None, None, None


async def save_telegram_message(msg: Message) -> None:
    """The reply target is saved too, so a thread can be read back."""
    reply_to_message = msg.reply_to_message
    if reply_to_message is not None:
        try:
            await _save_telegram_message_row(reply_to_message)
        except Exception as e:
            logger.warning(
                "Failed to save reply target %s for message %s in chat %s: %s",
                reply_to_message.message_id,
                msg.message_id,
                msg.chat.id,
                e,
            )

    await _save_telegram_message_row(msg)


async def _save_telegram_message_row(msg: Message) -> None:
    sender_chat = msg.sender_chat
    author = sender_chat or msg.from_user
    if not author:
        return

    for chat in (sender_chat, msg.chat):
        if not chat:
            continue
        try:
            await upsert_telegram_chat(chat)
        except Exception as e:
            logger.warning("Failed to upsert chat: %s", e)

    media_type, file_id = _extract_media(msg)
    fwd_chat_id, fwd_msg_id, fwd_user_id = _extract_forward(msg)
    reply_to_message = msg.reply_to_message

    await execute(
        insert(message_tg)
        .values(
            message_id=msg.message_id,
            date=msg.date.replace(tzinfo=None),
            chat_id=msg.chat.id,
            user_id=author.id,
            sender_chat_id=sender_chat.id if sender_chat else None,
            text=msg.text or msg.caption,
            reply_to_message_id=reply_to_message.message_id if reply_to_message else None,
            media_type=media_type,
            file_id=file_id,
            media_group_id=msg.media_group_id,
            forward_from_chat_id=fwd_chat_id,
            forward_from_message_id=fwd_msg_id,
            forward_from_user_id=fwd_user_id,
        )
        .on_conflict_do_nothing()
    )

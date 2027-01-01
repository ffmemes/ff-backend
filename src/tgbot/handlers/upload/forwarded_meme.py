import re
from collections.abc import Iterator
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

from telegram import Message

MEME_DEEP_LINK_REGEXP = re.compile(r"(?:m|s)_\d+_(\d+)")
URL_REGEXP = re.compile(r"https?://\S+")


def was_forwarded_from_bot(message: Message, bot_id: int) -> bool:
    sender = getattr(message.forward_origin, "sender_user", None)
    return sender is not None and sender.id == bot_id


def _iter_message_urls(message: Message) -> Iterator[str]:
    for text, entities in (
        (message.text, message.entities),
        (message.caption, message.caption_entities),
    ):
        if not text:
            continue
        for entity in entities or ():
            if entity.type == "text_link" and entity.url:
                yield entity.url
            elif entity.type == "url":
                yield text[entity.offset : entity.offset + entity.length]
        yield from (url.rstrip(".,)") for url in URL_REGEXP.findall(text))


def extract_meme_id_from_message(message: Message) -> int | None:
    for url in _iter_message_urls(message):
        query = parse_qs(urlparse(url).query)
        start = query.get("start") or query.get("startapp")
        match = MEME_DEEP_LINK_REGEXP.fullmatch(start[0]) if start else None
        if match:
            return int(match.group(1))
    return None


def format_age(published_at: datetime, *, now: datetime | None = None) -> str:
    delta = abs((now or datetime.now(UTC).replace(tzinfo=None)) - published_at)
    hours, remainder = divmod(delta.seconds, 3600)
    units = ((delta.days, "d"), (hours, "h"), (remainder // 60, "m"))
    return " ".join([f"{value}{unit}" for value, unit in units if value][:2]) or "< 1m"

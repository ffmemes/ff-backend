MAX_MEME_CAPTION_LENGTH = 200

STOP_WORDS = [
    "читать далее",
    "теперь в телеграм",
    "t.me/",
    "vk",
    "₽",
    "зараб",
    "выплат",
    "дарит",
    "подарок",
    "клик",
    "ooo",
    "ооо",
    "инн",
    "перейти",
    "источник",
    "фулл",
    "без цензуры",
    "секс",
    "порн",
    "xxx",
    "ххх",
    "porn",
    "18+",
    "onlyfans",
    "erid",
    "реклама",
    "телега",
    "баян",
    "подписы",
    "подписот",
    "подписат",
    "notcoin",
    "канал",
    "ссылк",
    "промокод",
    "депозит",
    "халява",
    "разыгрыв",
    "giveaway",
    "чат-бот",
    "заход",
    "crypto",
    "тинькофф",
    "сбербанк",
    "channel",
    "казино",
    "кэшбэк",
    "кешбэк",
    "узнай подробнее",
    "узнать подробнее",
    "бесплатн",
    "download movie",
    "download film",
    "click here",
    "1080p",
    "720p",
    "fast link",
    "nude",
    "naked",
    "comment in ->",
]

MENTION_WORDS = ["@", "http", "t.me/"]


def text_is_adverisement(original_text: str | None) -> bool:
    if original_text is None:
        return False
    text = original_text.lower().strip()
    return len(text) > MAX_MEME_CAPTION_LENGTH or any(word in text for word in STOP_WORDS)


def filter_caption(original_text: str | None) -> str | None:
    """None for an ad or a caption with a link or mention."""
    if original_text is None or text_is_adverisement(original_text):
        return None
    if any(word in original_text for word in MENTION_WORDS):
        return None
    return original_text

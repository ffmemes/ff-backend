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


def text_is_adverisement(original_text: str) -> bool:
    text = original_text.lower().strip()
    return len(text) > MAX_MEME_CAPTION_LENGTH or any(word in text for word in STOP_WORDS)


def has_mention(caption: str) -> bool:
    return any(word in caption for word in MENTION_WORDS)

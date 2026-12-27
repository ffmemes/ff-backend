"""Keep Telegram reporting memes sent through the share button.

`sent_` rows (src/tgbot/handlers/inline_share.py) exist only while the bot setting
"inline feedback" is 100%. Telegram has no method to read it back, so it is set again daily.
"""

from prefect import flow

from src.flows.hooks import notify_telegram_on_failure
from src.tgbot.bot import bot


@flow(name="Keep inline feedback on", on_failure=[notify_telegram_on_failure])
async def keep_inline_feedback_on() -> None:
    await bot.do_api_request("setMySettings", api_kwargs={"inline_feedback_share_denominator": 1})

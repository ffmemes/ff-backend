import json

from telegram import Bot
from telegram.request import BaseRequest

from src.flows.monitors import inline_feedback


class FakeTelegram(BaseRequest):
    def __init__(self):
        self.calls = []

    read_timeout = 1

    async def initialize(self): ...

    async def shutdown(self): ...

    async def do_request(self, url, method, request_data=None, **_):
        self.calls.append((url.rsplit("/", 1)[-1], request_data.json_parameters))
        return 200, json.dumps({"ok": True, "result": True}).encode()


async def test_telegram_is_asked_to_report_every_sent_meme(monkeypatch):
    telegram = FakeTelegram()
    monkeypatch.setattr(inline_feedback, "bot", Bot("1:x", request=telegram))

    await inline_feedback.keep_inline_feedback_on.fn()

    # 1 = every chosen result; 0 = none; 10, 100, 1000 = a sample.
    assert telegram.calls == [("setMySettings", {"inline_feedback_share_denominator": "1"})]

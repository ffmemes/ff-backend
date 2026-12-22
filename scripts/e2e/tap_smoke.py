#!/usr/bin/env python3
"""MTProto check of like and skip against the real bot, with the time a user waits.

Opens fresh meme messages with /start and taps their buttons as a user would:
a skip must put the next meme into the same message, a like must leave the liked
meme without reaction buttons and bring the next one as a new message.
Prints seconds from the tap to the button answer and to the next meme.

Env: TELEGRAM_API_ID, TELEGRAM_API_HASH, TELEGRAM_SESSION_STRING,
optional TELEGRAM_TEST_BOT_USERNAME (default ffmemesbot).
Use a test account, never a personal one. Taps are real reactions, keep runs short.

Usage:
    pip install -r requirements-e2e.txt
    python scripts/e2e/tap_smoke.py --messages 3 --skips 3 --likes 3
    python scripts/e2e/tap_smoke.py --tap-ids 2101 2105   # skip on messages left by an earlier run
"""

import argparse
import asyncio
import os
import re
import statistics
import sys
import time

from telethon import TelegramClient, events
from telethon.errors import BotResponseTimeoutError
from telethon.sessions import StringSession
from telethon.tl.functions.messages import GetBotCallbackAnswerRequest

BOT = os.environ.get("TELEGRAM_TEST_BOT_USERNAME", "ffmemesbot")
REACTION_DATA_RE = re.compile(rb"^r:(\d+):(\d+)")
LIKE, SKIP = 1, 2
TIMEOUT = 15
PAUSE = 2


def reactions(msg) -> dict[int, tuple[int, bytes]]:
    """reaction_id -> (meme_id, callback data) of the buttons under a message."""
    found = {}
    for row in getattr(msg.reply_markup, "rows", None) or []:
        for button in row.buttons:
            data = getattr(button.type, "data", None) or b""
            if match := REACTION_DATA_RE.match(data):
                found[int(match.group(2))] = (int(match.group(1)), data)
    return found


class Chat:
    def __init__(self, client: TelegramClient) -> None:
        self.client = client
        self.seen: asyncio.Queue = asyncio.Queue()
        for event in (events.NewMessage, events.MessageEdited):
            client.add_event_handler(self._on_message, event(chats=BOT, incoming=True))

    async def _on_message(self, event) -> None:
        self.seen.put_nowait((time.monotonic(), event.message))

    def _forget_seen(self) -> None:
        while not self.seen.empty():
            self.seen.get_nowait()

    async def next_meme(self, old_meme_id: int | None):
        async with asyncio.timeout(TIMEOUT):
            while True:
                at, msg = await self.seen.get()
                buttons = reactions(msg)
                if msg.media and buttons and buttons[SKIP][0] != old_meme_id:
                    return at, msg

    async def open_meme(self):
        await asyncio.sleep(PAUSE)
        self._forget_seen()
        await self.client.send_message(BOT, "/start")
        return (await self.next_meme(None))[1]

    async def tap(self, msg, reaction_id: int):
        meme_id, data = reactions(msg)[reaction_id]
        self._forget_seen()
        started = time.monotonic()
        answer = asyncio.create_task(self._answer(msg.id, data, started))
        at, shown = await self.next_meme(meme_id)
        return await answer, at - started, shown

    async def _answer(self, message_id: int, data: bytes, started: float) -> float | None:
        try:
            await self.client(GetBotCallbackAnswerRequest(BOT, message_id, data=data))
        except BotResponseTimeoutError:
            return None
        return time.monotonic() - started


async def check_tap(chat: Chat, msg, reaction_id: int, results: dict):
    name = {LIKE: "like", SKIP: "skip"}[reaction_id]
    answered, waited, shown = await chat.tap(msg, reaction_id)
    await asyncio.sleep(PAUSE)
    old = await chat.client.get_messages(BOT, ids=msg.id)
    new = await chat.client.get_messages(BOT, ids=shown.id)
    if reaction_id == SKIP:
        ok = shown.id == msg.id
    else:
        ok = shown.id != msg.id and old is not None and not reactions(old)
    ok = ok and answered is not None and set(reactions(new)) == {LIKE, SKIP}
    results.setdefault(name, []).append((ok, answered, waited))
    print(
        f"{'ok  ' if ok else 'FAIL'} {name} message {msg.id} -> {shown.id} "
        f"answer={answered and round(answered, 2)}s meme={waited:.2f}s old_deleted={old is None}"
    )
    return new


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--messages", type=int, default=2)
    parser.add_argument("--skips", type=int, default=3, help="skips in each message")
    parser.add_argument("--likes", type=int, default=3)
    parser.add_argument("--tap-ids", type=int, nargs="*", default=[])
    args = parser.parse_args()

    results: dict[str, list] = {}
    left = []
    session = StringSession(os.environ["TELEGRAM_SESSION_STRING"])
    api_id, api_hash = int(os.environ["TELEGRAM_API_ID"]), os.environ["TELEGRAM_API_HASH"]
    async with TelegramClient(session, api_id, api_hash) as client:
        chat = Chat(client)
        if args.tap_ids:
            for msg in await client.get_messages(BOT, ids=args.tap_ids):
                await check_tap(chat, msg, SKIP, results)
        else:
            msg = await chat.open_meme()
            for _ in range(args.likes):
                await asyncio.sleep(PAUSE)
                msg = await check_tap(chat, msg, LIKE, results)
            for _ in range(args.messages):
                msg = await chat.open_meme()
                for _ in range(args.skips):
                    await asyncio.sleep(PAUSE)
                    msg = await check_tap(chat, msg, SKIP, results)
                left.append(msg.id)

    for name, taps in results.items():
        answers = [a for _, a, _ in taps if a is not None]
        waits = [w for _, _, w in taps]
        print(
            f"{name}: {sum(ok for ok, _, _ in taps)}/{len(taps)} ok, "
            f"median answer {statistics.median(answers) if answers else float('nan'):.2f}s, "
            f"median meme {statistics.median(waits):.2f}s, max {max(waits):.2f}s"
        )
    if left:
        print("left for a later --tap-ids run:", *left)
    sys.exit(0 if all(ok for taps in results.values() for ok, _, _ in taps) else 1)


if __name__ == "__main__":
    asyncio.run(main())

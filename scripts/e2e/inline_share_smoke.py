#!/usr/bin/env python3
"""MTProto check of inline_share_v1 against the real bot, as a user would do it.

Account A asks the bot inline for `m<meme_id>` (what the share button does),
sends the result to its Saved Messages and checks what a friend would get:
the meme media, "via @bot" and the "more memes" button with `s_{A}_{meme}`.
Optional account B opens that link (`/start s_{A}_{meme}`) and must get a reply.
Works with INLINE_SHARE_ENABLED=false: only BotFather inline mode is needed.

Env: TELEGRAM_API_ID, TELEGRAM_API_HASH, TELEGRAM_SESSION_STRING (account A),
optional TELEGRAM_SESSION_STRING_B, TELEGRAM_TEST_BOT_USERNAME (default ffmemesbot).
Use test accounts, never a personal one.

Usage:
    pip install -r requirements-e2e.txt
    python scripts/e2e/inline_share_smoke.py              # meme from A's last bot message
    python scripts/e2e/inline_share_smoke.py 123 456 789  # e.g. one image, video, animation
Writes downloaded media to --out so a human can look at what the friend sees.
"""

import argparse
import asyncio
import os
import re
import sys
from pathlib import Path

from telethon import TelegramClient
from telethon.sessions import StringSession

BOT = os.environ.get("TELEGRAM_TEST_BOT_USERNAME", "ffmemesbot")
REACTION_DATA_RE = re.compile(rb"^r:(\d+):")


def client(session_env: str) -> TelegramClient:
    return TelegramClient(
        StringSession(os.environ[session_env]),
        int(os.environ["TELEGRAM_API_ID"]),
        os.environ["TELEGRAM_API_HASH"],
    )


def buttons(msg) -> list:
    if not msg or not msg.reply_markup or not hasattr(msg.reply_markup, "rows"):
        return []
    return [b for row in msg.reply_markup.rows for b in row.buttons]


async def last_meme_id(a: TelegramClient) -> int:
    for msg in await a.get_messages(BOT, limit=20):
        for b in buttons(msg):
            match = REACTION_DATA_RE.match(getattr(b.type, "data", None) or b"")
            if match:
                return int(match.group(1))
    sys.exit("no meme with reaction buttons in the last 20 bot messages; pass meme ids")


async def check_meme(a, b, me_id: int, meme_id: int, out: Path) -> bool:
    results = await a.inline_query(BOT, f"m{meme_id}")
    if len(results) != 1:
        print(f"FAIL m{meme_id}: {len(results)} inline results (inline mode off or meme hidden?)")
        return False

    sent = await results[0].click("me")
    bot_entity = await a.get_entity(BOT)
    [more] = buttons(sent) or [None]
    expected = f"start=s_{me_id}_{meme_id}"
    media_path = await a.download_media(sent, file=str(out / f"meme_{meme_id}"))
    checks = {
        "via_bot": sent.via_bot_id == bot_entity.id,
        "media": sent.media is not None,
        "no_caption": not sent.message,
        "more_button": bool(more and getattr(more.type, "url", "").endswith(expected)),
    }
    print(f"m{meme_id}: button={getattr(more, 'text', None)!r} media={media_path} {checks}")

    if b is not None:
        before = (await b.get_messages(BOT, limit=1) or [None])[0]
        await b.send_message(BOT, f"/start s_{me_id}_{meme_id}")
        await asyncio.sleep(8)
        after = (await b.get_messages(BOT, limit=1) or [None])[0]
        before_id = getattr(before, "id", None)
        checks["friend_got_reply"] = bool(after and not after.out and after.id != before_id)
        print(f"m{meme_id}: friend reply={checks['friend_got_reply']}")

    return all(checks.values())


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("meme_ids", nargs="*", type=int)
    parser.add_argument("--out", default="inline_share_smoke_out")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(exist_ok=True)

    a = client("TELEGRAM_SESSION_STRING")
    b = client("TELEGRAM_SESSION_STRING_B") if os.environ.get("TELEGRAM_SESSION_STRING_B") else None
    async with a:
        if b:
            await b.connect()
        me = await a.get_me()
        meme_ids = args.meme_ids or [await last_meme_id(a)]
        ok = [await check_meme(a, b, me.id, meme_id, out) for meme_id in meme_ids]
        if b:
            await b.disconnect()
    print("PASS" if all(ok) else "FAIL")
    sys.exit(0 if all(ok) else 1)


if __name__ == "__main__":
    asyncio.run(main())

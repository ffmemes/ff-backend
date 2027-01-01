"""Move a `meme_source` through moderation without the bot (docs/source-moderation-cli.md)."""

import argparse
import asyncio
import json
import sys

from src.storage.constants import MemeSourceStatus, MemeSourceType
from src.storage.moderation import (
    MemeSourceNotFoundError,
    advance_meme_source,
    get_source,
)
from src.storage.source_parsing import parse_telegram_source, parse_vk_source

PARSERS = {
    MemeSourceType.TELEGRAM.value: parse_telegram_source,
    MemeSourceType.VK.value: parse_vk_source,
}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.admin.advance_source",
        description=("Advance a meme_source through moderation states (language and/or status)."),
    )
    parser.add_argument(
        "--id",
        dest="meme_source_id",
        type=int,
        required=True,
        help="meme_source.id to advance.",
    )
    parser.add_argument(
        "--language",
        dest="language_code",
        help="ISO language code (e.g. ru, en). Skips if omitted.",
    )
    parser.add_argument(
        "--status",
        dest="status",
        choices=[s.value for s in MemeSourceStatus],
        help=("New status. Use parsing_enabled to clear in_moderation. Skips if omitted."),
    )
    parser.add_argument(
        "--moderator-id",
        dest="moderator_id",
        type=str,
        required=True,
        help=(
            "Stable identifier for who/what is moderating "
            "(e.g. 'operator:maintenance'). Persisted to the audit trail."
        ),
    )
    parser.add_argument(
        "--no-trigger-parse",
        dest="trigger_parse",
        action="store_false",
        help=("Skip kicking off the platform parser after flipping status to parsing_enabled."),
    )
    parser.add_argument(
        "--show",
        dest="show_only",
        action="store_true",
        help="Just print the current source row and exit (no writes).",
    )
    return parser


async def _run(args: argparse.Namespace) -> int:
    if args.show_only:
        src = await get_source(args.meme_source_id)
        if src is None:
            print(json.dumps({"ok": False, "error": "not_found", "id": args.meme_source_id}))
            return 1
        print(json.dumps({"ok": True, "source": dict(src)}, indent=2, default=str))
        return 0

    if args.language_code is None and args.status is None:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "no_change_requested",
                    "hint": "pass --language and/or --status",
                }
            )
        )
        return 2

    try:
        result = await advance_meme_source(
            args.meme_source_id,
            moderator_id=args.moderator_id,
            language_code=args.language_code,
            status=args.status,
        )
    except MemeSourceNotFoundError as e:
        print(json.dumps({"ok": False, "error": "not_found", "message": str(e)}))
        return 1
    except ValueError as e:
        print(json.dumps({"ok": False, "error": "bad_request", "message": str(e)}))
        return 2

    source = result["source"]
    parse = PARSERS.get(source["type"]) if args.trigger_parse else None
    if parse is not None and args.status == MemeSourceStatus.PARSING_ENABLED:
        await parse(args.meme_source_id, source["url"])
        parsed = True
    else:
        parsed = False

    payload = {
        "ok": True,
        "id": args.meme_source_id,
        "before_status": result["before_status"],
        "before_language_code": result["before_language_code"],
        "after_status": source["status"],
        "after_language_code": source["language_code"],
        "snoozed_count": result["snoozed_count"],
        "unsnoozed_count": result["unsnoozed_count"],
        "parsed": parsed,
        "moderator_id": args.moderator_id,
    }
    print(json.dumps(payload, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    return asyncio.run(_run(args))


if __name__ == "__main__":
    sys.exit(main())

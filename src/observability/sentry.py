"""Sentry's default scrubber misses free-form strings, contexts, Sentry Logs, the webhook
body (Telegram message text) and the secret-token header. Those are handled here."""

import logging
import re
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from enum import Enum
from typing import Literal

import sentry_sdk
from sentry_sdk.types import Event, Hint, Log
from telegram import Update

logger = logging.getLogger(__name__)

SENSITIVE_KEY_PARTS = (
    "api_key",
    "authorization",
    "database_url",
    "dsn",
    "hash",
    "openai",
    "openrouter",
    "password",
    "redis_url",
    "secret",
    "session",
    "token",
)
UPDATE_TYPES = (
    "message edited_message callback_query inline_query chosen_inline_result "
    "pre_checkout_query chat_member my_chat_member chat_boost"
).split()
PRIVATE_EVENT_KEYS = {"data", "vars", "params"}
FREE_TEXT_EVENT_KEYS = {"url", "value", "message", "formatted"}
RAW_FILE_ID_KEYS = {"file_id", "telegram_file_id", "raw_file_id"}
MAX_CONTEXT_STRING_LENGTH = 500
MAX_LOG_BODY_LENGTH = 2000
TEXT_SCRUBBERS = (
    (re.compile(r"https?://[^\s)>\]]+"), "[Filtered]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE), "Bearer [Filtered]"),
    (
        re.compile(
            r"(?i)\b(api[_-]?key|authorization|bot[_-]?token|dsn|password|secret|token)"
            r"\s*[:=]\s*([^\s,;]+)"
        ),
        r"\1=[Filtered]",
    ),
    (re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{20,}\b"), "[Filtered]"),
    (
        re.compile(r"\b(?=[A-Za-z0-9_-]{32,}\b)(?=.*[A-Za-z])(?=.*\d)[A-Za-z0-9_-]+\b"),
        "[Filtered]",
    ),
)


def before_send(event: Event, _hint: Hint) -> Event:
    for section in ("request", "exception", "logentry", "breadcrumbs"):
        _redact(event.get(section))
    return event


def _redact(node: object) -> None:
    if isinstance(node, list):
        for item in node:
            _redact(item)
    if isinstance(node, dict):
        for key in PRIVATE_EVENT_KEYS & node.keys():
            del node[key]
        for key, value in node.items():
            if _is_sensitive_key(key):
                node[key] = "[Filtered]"
            elif isinstance(value, str) and key in FREE_TEXT_EVENT_KEYS:
                node[key] = _scrub_text(value)
            else:
                _redact(value)


def before_send_log(log: Log, _hint: Hint) -> Log:
    attributes = log["attributes"]
    for key, value in attributes.items():
        if _is_sensitive_key(key) or key.lower().startswith("sentry.message.parameter."):
            attributes[key] = "[Filtered]"
        elif isinstance(value, str):
            attributes[key] = _scrub_text(value)
    log["body"] = _scrub_text(log["body"])
    return log


@contextmanager
def telegram_update_scope(update: Update) -> Iterator[None]:
    user, chat, message = update.effective_user, update.effective_chat, update.effective_message
    update_type = next((name for name in UPDATE_TYPES if getattr(update, name)), "unknown")
    with sentry_sdk.new_scope() as scope:
        scope.set_tag("ff.module", "telegram_update")
        scope.set_tag("telegram.update_type", update_type)
        if user:
            scope.set_user({"id": str(user.id)})
        if chat:
            scope.set_tag("telegram.chat_type", chat.type)
        if update.callback_query and update.callback_query.data:
            route = re.sub(r"\d+", "{id}", update.callback_query.data)
            scope.set_tag("telegram.callback_route", route[:120])
        ids = {
            "update_id": update.update_id,
            "chat_id": chat.id if chat else None,
            "message_id": message.message_id if message else None,
        }
        scope.set_context("telegram_update", ids)
        yield


def user_upload_observability_context(
    meme: Mapping[str, object], meme_upload: Mapping[str, object]
) -> dict[str, object]:
    return {
        "meme": {
            **{key: meme.get(key) for key in ("id", "type", "status", "language_code")},
            "has_telegram_file_id": bool(meme.get("telegram_file_id")),
        },
        "user_upload": {
            "upload_id": meme_upload.get("id"),
            **{key: meme_upload.get(key) for key in ("user_id", "message_id", "language_code")},
            "forward_origin_type": _part(meme_upload, "forward_origin").get("type"),
        },
        "telegram_media": {
            key: _part(meme_upload, "media").get(key)
            for key in ("file_size", "mime_type", "duration", "width", "height")
        },
    }


def _part(row: Mapping[str, object], key: str) -> dict[str, object]:
    value = row.get(key)
    return value if isinstance(value, dict) else {}


def capture_handled_issue(
    message: str,
    *,
    level: Literal["warning", "error"] = "warning",
    user_id: object = None,
    tags: Mapping[str, object] | None = None,
    contexts: Mapping[str, object] | None = None,
    error: BaseException | None = None,
) -> str | None:
    contexts = dict(contexts or {})
    if error is not None:
        contexts["error"] = {"type": type(error).__name__, "message": _scrub_text(str(error))}
    return _capture(
        level, user_id, tags, contexts, lambda: sentry_sdk.capture_message(message, level)
    )


def capture_handled_exception(
    message: str,
    error: BaseException,
    *,
    level: Literal["warning", "error"] = "error",
    user_id: object = None,
    tags: Mapping[str, object] | None = None,
    contexts: Mapping[str, object] | None = None,
) -> str | None:
    failure = {"message": message, "type": type(error).__name__}
    contexts = {**(contexts or {}), "handled_failure": failure}
    return _capture(level, user_id, tags, contexts, lambda: sentry_sdk.capture_exception(error))


def capture_telegram_storage_upload_failure(
    meme: Mapping[str, object],
    *,
    reason: str,
    attempt: int | None = None,
    max_attempts: int | None = None,
    content_size: int | None = None,
    error: BaseException | None = None,
    observability_context: Mapping[str, object] | None = None,
) -> str | None:
    context = observability_context or {}
    upload = {
        "reason": reason,
        "attempt": attempt,
        "max_attempts": max_attempts,
        "content_size": content_size,
        "meme_id": meme.get("id"),
        "meme_type": meme.get("type"),
    }
    return capture_handled_issue(
        "telegram_storage_upload.failed",
        user_id=_part(context, "user_upload").get("user_id"),
        tags={
            "ff.module": "telegram_storage_upload",
            "ff.failure_kind": reason,
            "meme.type": meme.get("type"),
            "error.type": type(error).__name__ if error else None,
        },
        contexts={**context, "telegram_storage_upload": upload},
        error=error,
    )


def sentry_log_extra(
    context: Mapping[str, object] | None = None, **values: object
) -> dict[str, object]:
    """Flat ``ff_*`` fields for a log record: scalars only, no secrets."""
    flat = {
        f"{namespace}_{key}": value
        for namespace in context or {}
        for key, value in _part(context or {}, namespace).items()
    }
    return {
        f"ff_{key}": _clean_scalar(value)
        for key, value in (flat | values).items()
        if (value is None or isinstance(value, Enum | str | int | float))
        and not _is_sensitive_key(key)
    }


def _capture(
    level: Literal["warning", "error"],
    user_id: object,
    tags: Mapping[str, object] | None,
    contexts: Mapping[str, object],
    send: Callable[[], str | None],
) -> str | None:
    try:
        with sentry_sdk.new_scope() as scope:
            scope.set_level(level)
            if user_id is not None:
                scope.set_user({"id": str(user_id)})
            for key, value in (tags or {}).items():
                if value is not None:
                    scope.set_tag(key, str(_clean_scalar(value))[:200].replace("\n", " "))
            for key in contexts:
                scope.set_context(key, _clean_context(_part(contexts, key)))
            return send()
    except Exception:
        logger.exception("Failed to capture handled Sentry event")
        return None


def _clean_context(context: dict[str, object]) -> dict[str, object]:
    return {
        key: "[Filtered]" if _is_sensitive_key(key) else _clean_scalar(value)
        for key, value in context.items()
        if key not in RAW_FILE_ID_KEYS
    }


def _clean_scalar(value: object) -> object:
    if isinstance(value, Enum):
        value = value.value
    if value is None or isinstance(value, int | float):
        return value
    return _shorten(str(value), MAX_CONTEXT_STRING_LENGTH)


def _scrub_text(text: str) -> str:
    for pattern, replacement in TEXT_SCRUBBERS:
        text = pattern.sub(replacement, text)
    return _shorten(text, MAX_LOG_BODY_LENGTH)


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "...[truncated]"


def _is_sensitive_key(key: str) -> bool:
    return any(part in key.lower() for part in SENSITIVE_KEY_PARTS)

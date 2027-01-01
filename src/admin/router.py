import base64
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from telegram.error import BadRequest

from src.admin.auth import require_admin_token
from src.admin.service import (
    MAX_INLINE_MEDIA_BYTES,
    InspectMedia,
    InspectPayload,
    build_meme_inspect_payload,
    media_content_type,
    media_filename,
    switch_meme,
)
from src.storage.upload import download_meme_content_from_tg
from src.tgbot.repo.memes import get_meme_by_id

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["Admin"], dependencies=[Depends(require_admin_token)])


@router.get("/memes/{meme_id}", response_model=dict[str, object])
async def inspect_meme(
    meme_id: int,
    include_media: bool = Query(
        default=False,
        description=(
            "If true, embed media as base64 when the file is <= 4MB. "
            "Prefer GET /admin/memes/{id}/media for larger files or binary save."
        ),
    ),
) -> InspectPayload:
    """Compact meme card: status, source, stats, OCR, media availability."""
    payload = await build_meme_inspect_payload(meme_id)
    if payload is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Meme not found")
    if include_media and payload["media"]["available"]:
        row = await get_meme_by_id(meme_id)
        if row and row["telegram_file_id"]:
            await _embed_media(payload["media"], row["telegram_file_id"])
    return payload


async def _embed_media(media: InspectMedia, file_id: str) -> None:
    try:
        content = await download_meme_content_from_tg(file_id)
    except Exception as error:
        logger.warning("admin inspect media download failed", exc_info=True)
        media["inline_error"] = f"download failed: {type(error).__name__}"
        return
    media["size_bytes"] = len(content)
    if len(content) <= MAX_INLINE_MEDIA_BYTES:
        media["base64"] = base64.b64encode(content).decode("ascii")
        return
    media["inline_error"] = (
        f"media too large for inline base64 ({len(content)} bytes > {MAX_INLINE_MEDIA_BYTES}); "
        f"use GET {media['download_path']}"
    )


class MemeStatusChange(BaseModel):
    status: Literal["ok", "rejected"]
    reason: str = Field(min_length=3, max_length=200)


@router.post("/memes/{meme_id}/status")
async def change_meme_status(meme_id: int, change: MemeStatusChange) -> dict[str, object]:
    """Take one live meme out of the feed, or bring back one taken out here."""
    if not await switch_meme(meme_id, on=change.status == "ok", reason=change.reason):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Only a live meme can go off, and only one switched off here can come back",
        )
    logger.info("admin meme status id=%s -> %s: %r", meme_id, change.status, change.reason)
    return {"id": meme_id, "status": change.status}


@router.get("/memes/{meme_id}/media")
async def download_meme_media(meme_id: int) -> Response:
    """Media bytes by the production bot: a Telegram file_id only resolves with it.

    A file over the Bot API limit is a 413, not a 502, so nobody retries it."""
    row = await get_meme_by_id(meme_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Meme not found")
    if not row["telegram_file_id"]:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Meme has no telegram_file_id (not uploaded to Telegram storage)",
        )
    try:
        content = await download_meme_content_from_tg(row["telegram_file_id"])
    except Exception as error:
        if isinstance(error, BadRequest) and "too big" in str(error).lower():
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE,
                "File is over the 20 MB Telegram Bot API download limit",
            ) from error
        logger.exception("admin media download failed meme_id=%s", meme_id)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            f"Telegram download failed: {type(error).__name__}: {error}",
        ) from error

    filename = media_filename(meme_id, row["type"])
    headers = {
        "Content-Disposition": f'inline; filename="{filename}"',
        "X-Meme-Id": str(meme_id),
        "X-Meme-Type": row["type"],
    }
    return Response(content, media_type=media_content_type(row["type"]), headers=headers)

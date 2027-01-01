import io
from unittest.mock import AsyncMock, Mock

import pytest
from PIL import Image, ImageDraw
from telegram import PhotoSize, Video

from src.database import engine
from src.storage import upload
from src.storage.constants import MemeStatus, MemeType
from src.storage.deduplication import dhash
from tests.factories import cleanup_test_data, create_meme, create_meme_source


def _image(seed: int, scale: float = 1.0, fmt="PNG", quality=95) -> bytes:
    img = Image.new("RGB", (400, 300), "white")
    draw = ImageDraw.Draw(img)
    for i in range(12):
        x, y = (seed * 37 + i * 53) % 400, (seed * 91 + i * 29) % 300
        draw.ellipse((x, y, x + 80, y + 60), fill=((seed * 50 + i * 20) % 256, 40, 200 - i * 10))
    img = img.resize((int(400 * scale), int(300 * scale)))
    buf = io.BytesIO()
    img.save(buf, fmt, quality=quality)
    return buf.getvalue()


def _bits(a: int, b: int) -> int:
    return bin((a ^ b) & (2**64 - 1)).count("1")


def test_dhash_stable_under_reencode_and_resize_far_for_different_images():
    original = dhash(_image(1))
    assert -(2**63) <= original < 2**63
    assert _bits(original, dhash(_image(1, fmt="JPEG", quality=60))) <= 4
    assert _bits(original, dhash(_image(1, scale=0.5))) <= 4
    assert _bits(original, dhash(_image(2))) >= 16


@pytest.mark.asyncio
async def test_upload_stores_image_hash(monkeypatch):
    content = _image(3)
    async with engine.connect() as conn:
        await create_meme_source(conn, id=10001)
        await create_meme(conn, id=10002, meme_source_id=10001, status="created")
        await conn.commit()

    bot = Mock(
        send_photo=AsyncMock(return_value=Mock(photo=[Mock(spec=PhotoSize, file_id="newer")]))
    )
    monkeypatch.setattr(upload, "bot", bot)
    try:
        result = await upload.upload_meme_content_to_tg(10002, MemeType.IMAGE, content)
        assert (result["image_hash"], result["status"]) == (dhash(content), MemeStatus.CREATED)
    finally:
        async with engine.connect() as conn:
            await cleanup_test_data(conn)


@pytest.mark.asyncio
async def test_hash_failure_does_not_break_upload():
    video = Mock(spec=Video, thumbnail=None)
    assert await upload._image_hash(b"", video) is None
    assert await upload._image_hash(b"not-an-image", Mock(spec=PhotoSize)) is None

import logging
from unittest.mock import AsyncMock

import pytest

from src.flows.storage import memes
from src.storage.constants import MemeSourceType


@pytest.mark.asyncio
async def test_process_cached_telegram_source_promotes_uploaded_memes(monkeypatch):
    create = AsyncMock()
    get_unloaded = AsyncMock(return_value=[{"id": 1}])
    upload = AsyncMock(return_value=True)
    finalize = AsyncMock()

    monkeypatch.setattr(memes, "get_run_logger", lambda: logging.getLogger(__name__))
    monkeypatch.setattr(memes, "create_memes_from_posts", create)
    monkeypatch.setattr(memes, "get_unloaded_memes", get_unloaded)
    monkeypatch.setattr(memes, "upload_meme_to_telegram", upload)
    monkeypatch.setattr(memes, "final_meme_pipeline", finalize)

    await memes.process_cached_telegram_source(42)

    create.assert_awaited_once_with(MemeSourceType.TELEGRAM, 42)
    get_unloaded.assert_awaited_once_with(MemeSourceType.TELEGRAM, 42)
    upload.assert_awaited_once_with({"id": 1})
    finalize.assert_awaited_once()

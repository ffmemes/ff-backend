import logging

import httpx
from prefect.client.schemas.objects import FlowRun, State
from prefect.flows import Flow

from src.config import settings

logger = logging.getLogger(__name__)


def notify_telegram_on_failure[**P, R](
    flow: Flow[P, R], flow_run: FlowRun, state: State[R]
) -> None:
    token, chat_id = settings.TELEGRAM_BOT_TOKEN, settings.ADMIN_LOGS_CHAT_ID
    if not token or not chat_id:
        logger.warning("Cannot send failure alert: no bot token or ADMIN_LOGS_CHAT_ID")
        return
    error = (state.message or "")[:500]
    text = f"Flow FAILED: {flow.name}\nRun: {flow_run.name}\nError: {error}"
    try:
        httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=10,
        )
    except httpx.HTTPError:
        logger.exception("Failed to send Telegram failure alert")

import logging

from app.config import settings
from app.telegram.bot import create_telegram_client


logger = logging.getLogger(__name__)


def _failure_result(status: str, error: str) -> dict:
    return {
        "success": False,
        "status": status,
        "message_id": None,
        "error": error,
    }


async def publish_post(text: str) -> dict:
    normalized_text = text.strip() if isinstance(text, str) else ""
    if not normalized_text:
        error = "Telegram post text must not be empty."
        logger.warning(error)
        return _failure_result("invalid_text", error)

    if not settings.telegram_configured:
        error = (
            "Telegram publishing is not configured. Set TELEGRAM_API_ID, "
            "TELEGRAM_API_HASH, TELEGRAM_SESSION and TELEGRAM_PUBLISH_CHANNEL."
        )
        logger.warning(error)
        return _failure_result("not_configured", error)

    client = None
    try:
        client = create_telegram_client()
        await client.connect()

        if not await client.is_user_authorized():
            error = "Telegram session is not authorized."
            logger.error(error)
            return _failure_result("not_authorized", error)

        message = await client.send_message(
            settings.telegram_publish_channel,
            normalized_text,
        )
        message_id = getattr(message, "id", None)
        logger.info(
            "Post published to Telegram channel=%s message_id=%s",
            settings.telegram_publish_channel,
            message_id,
        )
        return {
            "success": True,
            "status": "published",
            "message_id": message_id,
            "error": None,
        }
    except Exception as exc:
        logger.exception("Telegram publication failed")
        return _failure_result("failed", str(exc))
    finally:
        if client is not None and client.is_connected():
            await client.disconnect()

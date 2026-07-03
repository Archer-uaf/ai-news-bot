from telethon import TelegramClient
from telethon.sessions import StringSession

from app.config import settings


def create_telegram_client() -> TelegramClient:
    if not settings.telegram_client_configured:
        raise RuntimeError(
            "Telegram client is not configured. Set TELEGRAM_API_ID, "
            "TELEGRAM_API_HASH and TELEGRAM_SESSION."
        )

    try:
        api_id = int(settings.telegram_api_id)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("TELEGRAM_API_ID must be a valid integer.") from exc

    if api_id <= 0:
        raise RuntimeError("TELEGRAM_API_ID must be a positive integer.")

    try:
        session = StringSession(settings.telegram_session.strip())
    except ValueError as exc:
        raise RuntimeError(
            "TELEGRAM_SESSION must contain a valid Telethon StringSession."
        ) from exc

    return TelegramClient(
        session,
        api_id,
        settings.telegram_api_hash.strip(),
    )

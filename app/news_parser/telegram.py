import asyncio
import logging

from datetime import timezone

from telethon.errors import RPCError

from app.config import settings
from app.telegram.bot import create_telegram_client


logger = logging.getLogger(__name__)

def parse_telegram_channel(channel_url: str, source_name: str, limit: int = 20):
    if not settings.telegram_client_configured:
        logger.warning("Telegram credentials are not configured; skipping Telegram parsing.")
        return []

    try:
        return asyncio.run(_parse_telegram_channel_async(channel_url, source_name, limit))
    except RuntimeError:
        loop = asyncio.new_event_loop()
        try:
            asyncio.set_event_loop(loop)
            return loop.run_until_complete(
                _parse_telegram_channel_async(channel_url, source_name, limit)
            )
        finally:
            loop.close()
    except Exception as exc:
        logger.exception(
            "Telegram parsing failed for source=%s url=%s: %s",
            source_name, channel_url, exc,
        )
        return []


async def _parse_telegram_channel_async(channel_url: str, source_name: str, limit: int = 20):
    items = []
    client = None

    try:
        client = create_telegram_client()
        await client.connect()
        if not await client.is_user_authorized():
            logger.error("Telegram session is not authorized; skipping Telegram parsing.")
            return []

        entity = await client.get_entity(channel_url)
        async for message in client.iter_messages(entity, limit=limit):
            text = (message.message or "").strip()
            if not text:
                continue

            first_line = text.splitlines()[0].strip()
            title = first_line[:200] if first_line else f"Telegram post from {source_name}"
            message_url = None
            username = getattr(entity, "username", None)

            if username and message.id:
                message_url = f"https://t.me/{username}/{message.id}"
            published_at = message.date

            if published_at and published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)

            items.append({
                "title": title,
                "url": message_url,
                "summary": text[:1000],
                "source": source_name,
                "published_at": published_at,
                "raw_text": text,
            })

        logger.info(
            "Parsed %d Telegram messages from source=%s channel=%s",
            len(items), source_name, channel_url,
        )
        return items

    except RPCError as exc:
        logger.error(
            "Telegram RPC error for source=%s channel=%s: %s",
            source_name, channel_url, exc,
        )
        return []
    except Exception as exc:
        logger.exception(
            "Unexpected Telegram parsing error for source=%s channel=%s: %s",
            source_name, channel_url, exc,
        )
        return []
    finally:
        if client is not None and client.is_connected():
            await client.disconnect()

import logging

from fastapi import FastAPI

from contextlib import asynccontextmanager

from app.db import Base, engine, AsyncSessionLocal
from sqlalchemy import select, func

from app.api.endpoints import api_router
from app.models import Source



from app.utils import setup_logging


setup_logging()
logger = logging.getLogger(__name__)

_DEFAULT_SOURCES = [
    {"name": "KyivVlada.com.ua",  "type": "site", "url": "https://kyivvlada.com.ua/news/feed/", "enabled": True},
    {"name": "Vechirniy.kyiv.ua", "type": "site", "url": "https://vechirniy.kyiv.ua/feed/",    "enabled": True},
    {"name": "Kyiv.news",         "type": "site", "url": "https://kyiv.news/feed/",            "enabled": True},
    {"name": "Kyiv.Operative",    "type": "tg",   "url": "kyivoperat",                         "enabled": True},
    {"name": "Truexa.Kyiv",       "type": "tg",   "url": "truexakyiv",                         "enabled": True},
    {"name": "Kiev.Info",         "type": "tg",   "url": "kievinfo_kyiv",                      "enabled": True},
]


async def seed_default_sources():
    async with AsyncSessionLocal() as db:
        count = await db.scalar(select(func.count()).select_from(Source))
        if count == 0:
            db.add_all([Source(**s) for s in _DEFAULT_SOURCES])
            await db.commit()
            logger.info("Seeded %d default sources into the database.", len(_DEFAULT_SOURCES))
        else:
            logger.info("Sources table already populated (%d rows), skipping seed.", count)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await seed_default_sources()

    yield

app = FastAPI(
    title="AI Kyiv News",
    version="1.0",
    description=(
        "Automated Telegram news channel powered by FastAPI, Celery, RabbitMQ and OpenAI. "
        "Parses Kyiv news sources, generates posts with GPT-4o and publishes via Telethon."
    ),
    lifespan=lifespan,
)

app.include_router(api_router, prefix="/api")
import asyncio
import hashlib
import logging
import re

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.db import SyncSessionLocal
from app.models import Keyword, NewsItem, Post, Source
from celery_worker import celery_app


logger = logging.getLogger(__name__)
BLACKLIST_WORDS = (
    "реклама",
    "збір",
    "розіграш",
    "підписуйтесь",
    "казино",
    "ставка",
)
PUBLISH_LOCK_ID = 894_271


def _normalize_title(title: str) -> str:
    normalized = re.sub(r"[^\w]+", " ", title.casefold(), flags=re.UNICODE)
    return " ".join(normalized.split())


def _content_hash(title: str, summary: str | None, raw_text: str | None) -> str:
    body = summary or raw_text or ""
    content = f"{_normalize_title(title)}\n{' '.join(body.casefold().split())}"
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _serialize_items(items: list[dict]) -> list[dict]:
    serialized = []
    for item in items:
        serialized_item = dict(item)
        published_at = serialized_item.get("published_at")
        if isinstance(published_at, datetime):
            serialized_item["published_at"] = published_at.isoformat()
        serialized.append(serialized_item)
    return serialized


@celery_app.task(name="tasks.parse_sites_task", bind=True, max_retries=3)
def parse_sites_task(self):
    from app.news_parser.sites import RssParser

    try:
        with SyncSessionLocal() as db:
            sources = db.execute(
                select(Source).where(Source.type == "site", Source.enabled.is_(True))
            ).scalars().all()
            source_configs = [
                {"source_name": source.name, "rss_url": source.url}
                for source in sources
            ]

        items = []
        for config in source_configs:
            items.extend(RssParser(config).parse())

        if items:
            filter_and_store_task.delay(_serialize_items(items))
        logger.info("parse_sites_task fetched %d items", len(items))
        return {"fetched_sites_items": len(items)}
    except Exception as exc:
        logger.exception("parse_sites_task failed")
        raise self.retry(exc=exc, countdown=60)


@celery_app.task(name="tasks.parse_telegram_task", bind=True, max_retries=3)
def parse_telegram_task(self):
    from app.news_parser.telegram import parse_telegram_channel

    try:
        with SyncSessionLocal() as db:
            sources = db.execute(
                select(Source).where(Source.type == "tg", Source.enabled.is_(True))
            ).scalars().all()
            source_configs = [(source.url, source.name) for source in sources]

        items = []
        for channel_url, source_name in source_configs:
            items.extend(parse_telegram_channel(channel_url, source_name))

        if items:
            filter_and_store_task.delay(_serialize_items(items))
        logger.info("parse_telegram_task fetched %d items", len(items))
        return {"fetched_tg_items": len(items)}
    except Exception as exc:
        logger.exception("parse_telegram_task failed")
        raise self.retry(exc=exc, countdown=60)


@celery_app.task(name="tasks.filter_and_store_task")
def filter_and_store_task(items: list):
    with SyncSessionLocal() as db:
        enabled_sources = {
            name.strip().casefold()
            for name in db.execute(
                select(Source.name).where(Source.enabled.is_(True))
            ).scalars().all()
        }
        keywords = [
            word.strip().casefold()
            for word in db.execute(select(Keyword.word)).scalars().all()
            if word.strip()
        ]
        existing_news = db.execute(select(NewsItem)).scalars().all()
        known_urls = {news.url for news in existing_news if news.url}
        known_titles = {
            _normalize_title(news.title) for news in existing_news if news.title
        }
        known_hashes = {
            _content_hash(news.title, news.summary, news.raw_text)
            for news in existing_news
            if news.title
        }

        saved_ids = []
        skipped_count = 0
        duplicate_count = 0

        for item in items:
            title = str(item.get("title") or "").strip()
            summary = str(item.get("summary") or "").strip() or None
            raw_text = str(item.get("raw_text") or "").strip() or None
            source = str(item.get("source") or "").strip()
            url = str(item.get("url") or "").strip() or None

            if not title or not source:
                skipped_count += 1
                continue
            if source.casefold() not in enabled_sources:
                skipped_count += 1
                continue

            searchable_text = " ".join(
                value for value in (title, summary, raw_text) if value
            ).casefold()
            if any(blocked in searchable_text for blocked in BLACKLIST_WORDS):
                skipped_count += 1
                continue
            if keywords and not any(keyword in searchable_text for keyword in keywords):
                skipped_count += 1
                continue

            normalized_title = _normalize_title(title)
            content_hash = _content_hash(title, summary, raw_text)
            if (
                (url and url in known_urls)
                or normalized_title in known_titles
                or content_hash in known_hashes
            ):
                duplicate_count += 1
                continue

            published_at = item.get("published_at")
            if isinstance(published_at, str):
                try:
                    published_at = datetime.fromisoformat(published_at)
                except ValueError:
                    published_at = None
            if not isinstance(published_at, datetime):
                published_at = datetime.now(timezone.utc)

            news = NewsItem(
                title=title,
                url=url,
                summary=summary,
                source=source,
                published_at=published_at,
                raw_text=raw_text,
            )
            db.add(news)
            try:
                db.commit()
                db.refresh(news)
            except IntegrityError:
                db.rollback()
                duplicate_count += 1
                continue

            saved_ids.append(news.id)
            if url:
                known_urls.add(url)
            known_titles.add(normalized_title)
            known_hashes.add(content_hash)

        for news_id in saved_ids:
            generate_post_task.delay(news_id)

        return {
            "saved_count": len(saved_ids),
            "skipped_count": skipped_count,
            "duplicate_count": duplicate_count,
        }


@celery_app.task(name="tasks.generate_post_task", bind=True, max_retries=3)
def generate_post_task(self, news_id: int):
    from app.ai.generator import generate_post_text

    with SyncSessionLocal() as db:
        news = db.get(NewsItem, news_id)
        if not news:
            return False

        try:
            generated_text = generate_post_text(news)
        except Exception as exc:
            logger.exception("AI generation failed for news_id=%d", news_id)
            if self.request.retries >= self.max_retries:
                db.add(Post(
                    news_id=news_id,
                    generated_text="[generation failed]",
                    status="generation_failed",
                ))
                db.commit()
            raise self.retry(exc=exc, countdown=120)

        post = Post(
            news_id=news_id,
            generated_text=generated_text,
            status="publish_pending" if settings.auto_publish_enabled else "generated",
        )
        db.add(post)
        db.commit()
        db.refresh(post)
        return post.id


def _cooldown_remaining(db, now: datetime) -> timedelta | None:
    last_published = db.execute(
        select(Post)
        .where(Post.status == "published", Post.published_at.is_not(None))
        .order_by(Post.published_at.desc(), Post.id.desc())
        .limit(1)
    ).scalars().first()
    if not last_published:
        return None

    published_at = last_published.published_at
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=timezone.utc)

    interval = timedelta(minutes=settings.publish_interval_minutes)
    elapsed = now - published_at
    return interval - elapsed if elapsed < interval else None


def _publish_one_post(post_id: int | None = None) -> dict:
    from app.telegram.publisher import publish_post

    with SyncSessionLocal() as db:
        # Serialize publication attempts across Celery worker processes.
        lock_acquired = db.execute(
            select(func.pg_try_advisory_xact_lock(PUBLISH_LOCK_ID))
        ).scalar_one()
        if not lock_acquired:
            return {
                "success": False,
                "status": "publisher_busy",
                "post_id": post_id,
                "error": None,
            }

        now = datetime.now(timezone.utc)
        remaining = _cooldown_remaining(db, now)
        if remaining is not None:
            return {
                "success": False,
                "status": "cooldown",
                "post_id": post_id,
                "remaining_seconds": max(1, int(remaining.total_seconds())),
                "error": None,
            }

        if post_id is None:
            post = db.execute(
                select(Post)
                .where(Post.status.in_(["publish_pending", "generated"]))
                .order_by(Post.id.asc())
                .limit(1)
            ).scalars().first()
        else:
            post = db.get(Post, post_id)

        if not post:
            return {
                "success": False,
                "status": "empty_queue",
                "post_id": post_id,
                "error": None,
            }
        if post.status == "published":
            return {
                "success": True,
                "status": "already_published",
                "post_id": post.id,
                "error": None,
            }

        try:
            result = asyncio.run(publish_post(post.generated_text))
        except Exception as exc:
            result = {
                "success": False,
                "status": "publish_failed",
                "message_id": None,
                "error": str(exc),
            }

        if result["success"]:
            post.status = "published"
            post.published_at = datetime.now(timezone.utc)
        else:
            post.status = "publish_failed"
        db.commit()

        return {
            **result,
            "post_id": post.id,
        }


@celery_app.task(name="tasks.publish_next_pending_task")
def publish_next_pending_task():
    if not settings.auto_publish_enabled:
        return {
            "success": False,
            "status": "disabled",
            "post_id": None,
            "error": None,
        }
    return _publish_one_post()


@celery_app.task(name="tasks.publish_telegram_task", bind=True, max_retries=3)
def publish_telegram_task(self, post_id: int):
    result = _publish_one_post(post_id)
    if result["status"] == "publish_failed":
        error = RuntimeError(result["error"] or "Telegram publication failed.")
        logger.error("Publish failed for post_id=%d: %s", post_id, error)
        raise self.retry(exc=error, countdown=120)
    return result

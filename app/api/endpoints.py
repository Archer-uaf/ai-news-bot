import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.config import settings

from fastapi import APIRouter, Depends, HTTPException, Query

from app.models import Source, Keyword, NewsItem, Post
from app.api.schemas import (
    SourceCreate,
    SourceUpdate,
    SourceOut,
    KeywordCreate,
    KeywordOut,
    NewsItemOut,
    PostOut,
    TriggerResponse,
    GenerateRequest,
    GenerateResponse,
    PublishResponse,
    HealthResponse,
)


logger = logging.getLogger(__name__)
api_router = APIRouter()

# Health

@api_router.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check(db: AsyncSession = Depends(get_db)):
    try:
        await db.execute(select(1))
        db_status = "ok"
    except Exception:
        db_status = "error"
    return HealthResponse(
        status="ok" if db_status == "ok" else "error",
        database=db_status,
        openai_configured=settings.openai_configured,
        telegram_configured=settings.telegram_configured,
    )


# Sources (/api/sources/)

@api_router.get("/sources/", response_model=list[SourceOut], tags=["Sources"])
async def list_sources(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Source))
    return result.scalars().all()

@api_router.post("/sources/", response_model=SourceOut, status_code=201, tags=["Sources"])
async def create_source(body: SourceCreate, db: AsyncSession = Depends(get_db)):
    source = Source(**body.model_dump())
    db.add(source)
    await db.commit()
    await db.refresh(source)
    return source

@api_router.get("/sources/{source_id}", response_model=SourceOut, tags=["Sources"])
async def get_source(source_id: int, db: AsyncSession = Depends(get_db)):
    source = await db.get(Source, source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")
    return source

@api_router.patch("/sources/{source_id}", response_model=SourceOut, tags=["Sources"])
async def update_source(source_id: int, body: SourceUpdate, db: AsyncSession = Depends(get_db)):
    source = await db.get(Source, source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(source, field, value)
    await db.commit()
    await db.refresh(source)
    return source

@api_router.delete("/sources/{source_id}", status_code=204, tags=["Sources"])
async def delete_source(source_id: int, db: AsyncSession = Depends(get_db)):
    source = await db.get(Source, source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")
    await db.delete(source)
    await db.commit()


# Keywords (/api/keywords/)

@api_router.get("/keywords/", response_model=list[KeywordOut], tags=["Keywords"])
async def list_keywords(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Keyword))
    return result.scalars().all()


# В app/api/endpoints.py:

@api_router.post("/keywords/", response_model=KeywordOut, status_code=201, tags=["Keywords"])
async def create_keyword(body: KeywordCreate, db: AsyncSession = Depends(get_db)):
    from sqlalchemy.exc import IntegrityError

    clean_word = body.word.strip().lower()

    keyword = Keyword(word=clean_word)
    db.add(keyword)
    try:
        await db.commit()
        await db.refresh(keyword)
        return keyword
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"The keyword '{body.word}' already exists!"
        )

@api_router.delete("/keywords/{keyword_id}", status_code=204, tags=["Keywords"])
async def delete_keyword(keyword_id: int, db: AsyncSession = Depends(get_db)):
    kw = await db.get(Keyword, keyword_id)
    if not kw:
        raise HTTPException(status_code=404, detail="Keyword not found")
    await db.delete(kw)
    await db.commit()


# News

@api_router.get("/news/", response_model=list[NewsItemOut], tags=["News"])
async def list_news(
    skip: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=50, ge=1, le=500, description="Max records to return"),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(NewsItem)
        .order_by(NewsItem.published_at.desc())
        .offset(skip)
        .limit(limit)
    )
    return result.scalars().all()

@api_router.delete("/news/{news_id}", status_code=204, tags=["News"])
async def delete_news(news_id: int, db: AsyncSession = Depends(get_db)):
    news = await db.get(NewsItem, news_id)
    if not news:
        raise HTTPException(status_code=404, detail="News not found")

    posts_result = await db.execute(select(Post).where(Post.news_id == news_id))
    for post in posts_result.scalars().all():
        await db.delete(post)

    await db.delete(news)
    await db.commit()


# Posts (/api/posts/)
@api_router.get("/posts/", response_model=list[PostOut], tags=["Posts"])
async def list_posts(
    skip: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=50, ge=1, le=500, description="Max records to return"),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Post)
        .order_by(Post.id.desc())
        .offset(skip)
        .limit(limit)
    )
    return result.scalars().all()

@api_router.delete("/posts/{post_id}", status_code=204, tags=["Posts"])
async def delete_post(post_id: int, db: AsyncSession = Depends(get_db)):
    post = await db.get(Post, post_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    news_id = post.news_id
    await db.delete(post)
    await db.commit()
    if news_id:
        news = await db.get(NewsItem, news_id)
        if news:
            await db.delete(news)
            await db.commit()

@api_router.get("/posts/errors/", response_model=list[PostOut], tags=["Posts"])
async def list_failed_posts(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Post)
        .where(Post.status.in_(["generation_failed", "publish_failed"]))
        .order_by(Post.id.desc())
    )
    return result.scalars().all()

@api_router.post("/posts/{post_id}/publish", response_model=PublishResponse, tags=["Posts"])
async def publish_post_api(post_id: int, db: AsyncSession = Depends(get_db)):
    from app.tasks import publish_telegram_task

    post = await db.get(Post, post_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    if post.status == "published":
        return PublishResponse(post_id=post_id, status="already_published")
    post.status = "publish_pending"
    await db.commit()
    publish_telegram_task.delay(post_id)
    return PublishResponse(post_id=post_id, status="queued")


# Tasks

@api_router.post("/parse/trigger", response_model=TriggerResponse, tags=["Tasks"])
async def trigger_parse():
    from app.tasks import parse_sites_task, parse_telegram_task

    task_sites = parse_sites_task.delay()
    task_tg = parse_telegram_task.delay()
    return TriggerResponse(
        sites_task_id=task_sites.id,
        telegram_task_id=task_tg.id,
        status="queued",
    )

@api_router.post("/generate/", response_model=GenerateResponse, tags=["Tasks"])
async def generate_post(body: GenerateRequest, db: AsyncSession = Depends(get_db)):
    from app.ai.generator import generate_post_text

    news = await db.get(NewsItem, body.news_id)
    if not news:
        raise HTTPException(status_code=404, detail="NewsItem not found")

    try:
        generated_text = generate_post_text(news)
    except Exception as e:
        logger.error("Generation failed for news_id=%d: %s", body.news_id, e)
        raise HTTPException(status_code=502, detail=f"AI generation failed: {e}")

    post = Post(news_id=body.news_id, generated_text=generated_text, status="generated")
    db.add(post)
    await db.commit()
    await db.refresh(post)

    if settings.auto_publish_enabled:
        post.status = "publish_pending"
        await db.commit()

    return GenerateResponse(
        post_id=post.id,
        news_id=post.news_id,
        generated_text=post.generated_text,
        status=post.status,
    )



# AI News Bot

[Русская версия](README.ru.md)

AI News Bot is an educational MVP and course project for automating a Telegram news channel. It collects news from RSS feeds and public Telegram channels, filters and deduplicates items, generates short posts through the OpenAI API, and publishes queued posts through Telethon with a configurable cooldown.

This repository demonstrates the required integrations and workflow. It is not positioned as a production-ready service.

## Technology stack

- Python 3.12+
- FastAPI and Pydantic
- SQLAlchemy and PostgreSQL
- Celery, RabbitMQ, and Redis
- OpenAI Python SDK
- Telethon with `StringSession`
- Docker Compose

## Architecture

```text
RSS feeds ───────────────┐
                        ├─> Celery parse tasks
Telegram channels ──────┘          │
                                   v
                      filter + deduplicate + store
                                   │
                                   v
                         OpenAI post generation
                                   │
                                   v
                       generated / publish_pending
                                   │
                                   v
                    scheduled Telethon publication
```

- FastAPI provides source, keyword, news, post, generation, publication, and monitoring endpoints.
- Celery Beat starts RSS and Telegram collection every 30 minutes.
- `AUTO_PUBLISH_ENABLED=true` places generated posts in the publication queue; `false` leaves them available for manual publication.
- Celery Beat runs `tasks.publish_next_pending_task` every 5 minutes. The task publishes at most one queued post when the cooldown has expired.
- `PUBLISH_INTERVAL_MINUTES` defines the minimum cooldown between successful publications.

## Project structure

```text
app/
├── ai/                    # OpenAI client and post generator
├── api/                   # FastAPI routes and Pydantic schemas
├── news_parser/           # RSS and Telegram parsers
├── telegram/              # Shared Telethon client and publisher
├── config.py              # Environment settings
├── db.py                  # Async and sync SQLAlchemy sessions
├── main.py                # FastAPI application
├── models.py              # ORM models
└── tasks.py               # Celery chain, filtering, deduplication, publication
celery_worker.py           # Celery application and Beat schedule
docker-compose.yml         # Development services
Dockerfile
```

## Environment variables

Copy `.env.example` to `.env` and provide local credentials. Never commit `.env`, API keys, Telegram session strings, or `*.session` files.

| Variable | Purpose |
| --- | --- |
| `PG_USERNAME` | PostgreSQL user |
| `PG_PASSWORD` | PostgreSQL password |
| `PG_URL` | PostgreSQL host and port, for example `postgres:5432` |
| `PG_NAME` | PostgreSQL database |
| `RABBITMQ_URL` | Celery broker URL |
| `REDIS_URL` | Celery result backend URL |
| `OPENAI_API_KEY` | OpenAI API key; required only for generation |
| `OPENAI_MODEL` | OpenAI model name, default template value: `gpt-4o` |
| `TELEGRAM_API_ID` | Telegram application ID |
| `TELEGRAM_API_HASH` | Telegram application hash |
| `TELEGRAM_SESSION` | Authorized serialized Telethon `StringSession` |
| `TELEGRAM_PUBLISH_CHANNEL` | Target channel username or numeric ID |
| `AUTO_PUBLISH_ENABLED` | Queue generated posts for scheduled publication |
| `PUBLISH_INTERVAL_MINUTES` | Minimum interval between successful publications |

The template uses `AUTO_PUBLISH_ENABLED=false` and `PUBLISH_INTERVAL_MINUTES=60` as safe defaults.

## OpenAI API key

Set `OPENAI_API_KEY` in the local `.env`. The application and Swagger can start without the key, but `POST /api/generate/` will return a generation error until a valid key is configured. Generated channel posts contain only the generated text; source URLs are not appended.

## Telegram StringSession

`TELEGRAM_SESSION` must be an already authorized serialized Telethon `StringSession`, not a filename or path. The parser and publisher use the same session format.

A `StringSession` grants access to the authorized Telegram account/session and must be stored as a secret. Never commit `.env`, `*.session`, or `*.session-journal` files.

Minimal one-time generation example:

```python
from telethon.sync import TelegramClient
from telethon.sessions import StringSession

api_id = int(input("API ID: "))
api_hash = input("API HASH: ")

with TelegramClient(StringSession(), api_id, api_hash) as client:
    print(client.session.save())
```

Copy the printed string to `TELEGRAM_SESSION` in `.env`. Do not store the output in source files or commit it.

## Local startup

Requirements: Python 3.12+, PostgreSQL, RabbitMQ, and Redis.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

For local development, services are reached through host ports. Use these values in `.env`:

```dotenv
PG_URL=localhost:5432
RABBITMQ_URL=amqp://guest:guest@localhost:5672//
REDIS_URL=redis://localhost:6379/0
```

Start PostgreSQL, RabbitMQ, and Redis with Docker Compose:

```bash
docker compose up -d postgres rabbitmq redis
```

Start FastAPI:

```powershell
uvicorn app.main:app --reload
```

Start the Celery worker and Beat in separate terminals:

```powershell
celery -A celery_worker.celery_app worker --loglevel=info --pool=solo
celery -A celery_worker.celery_app beat --loglevel=info
```

The `--pool=solo` option is suitable for local Windows development. On other platforms the default pool may be used.

## Docker Compose startup

Create `.env`, then run:

Inside the Compose network, containers reach infrastructure services by their service names. Use:

```dotenv
PG_URL=postgres:5432
RABBITMQ_URL=amqp://guest:guest@rabbitmq:5672//
REDIS_URL=redis://redis:6379/0
```

```bash
docker compose up --build
```

The Compose configuration starts:

- API on `http://localhost:8000`
- Flower on `http://localhost:5555`
- PostgreSQL on port `5432`
- RabbitMQ on ports `5672` and `15672`
- Redis on port `6379`
- Celery worker and Celery Beat

## Windows helper scripts

- `run_local.bat` starts PostgreSQL, RabbitMQ, and Redis in Docker, then runs FastAPI, the Celery worker, and Celery Beat locally.
- `run_docker.bat` starts the complete Docker Compose stack.
- `stop_docker.bat` stops the Docker Compose services.

## Swagger UI

- Swagger UI: `http://localhost:8000/docs`
- OpenAPI schema: `http://localhost:8000/openapi.json`
- Health check: `http://localhost:8000/api/health`

## Manual acceptance test in Swagger

For a safe acceptance run, start with `AUTO_PUBLISH_ENABLED=false`.

1. Run `GET /api/health` and verify that `database` is `ok`.
2. Run `POST /api/sources/` to add a unique RSS or Telegram source.
3. Run `POST /api/keywords/` to add a filtering keyword.
4. Run `POST /api/parse/trigger` and verify that Celery task IDs are returned.
5. After the worker finishes, run `GET /api/news/` and select a `news_id`.
6. Run `POST /api/generate/` with `{ "news_id": <actual_news_id> }`, using the ID returned by `GET /api/news/`, and verify the generated post.
7. Run `GET /api/posts/` and verify the post status.
8. Run `POST /api/posts/{post_id}/publish` only when intentionally testing real publication to the configured Telegram channel. The task respects `PUBLISH_INTERVAL_MINUTES`.
9. Run `GET /api/posts/errors/` to inspect failed generation or publication records.

## Documentation references

- [FastAPI interactive API documentation](https://fastapi.tiangolo.com/tutorial/first-steps/#interactive-api-docs): the project exposes Swagger UI at `/docs`.
- [Celery workers](https://docs.celeryq.dev/en/stable/userguide/workers.html) and [periodic tasks](https://docs.celeryq.dev/en/stable/userguide/periodic-tasks.html): the worker executes queued tasks, while Celery Beat schedules periodic parsing and publication checks.
- [Telethon sessions](https://docs.telethon.dev/en/stable/concepts/sessions.html): the project stores an authorized session as `StringSession`.
- [Docker Compose networking](https://docs.docker.com/compose/how-tos/networking/): inside the Compose network, PostgreSQL, RabbitMQ, and Redis are available by the service names `postgres`, `rabbitmq`, and `redis`.

## Checks

```bash
python -m compileall app
python -B -c "import app.main; import app.tasks; import celery_worker; app.main.app.openapi(); print('imports ok')"
```

## Course assignment checklist

| Requirement | Status | Notes |
| --- | --- | --- |
| Website/RSS parsing | Implemented | Generic RSS parser for enabled sources |
| Public Telegram parsing | Implemented | Telethon parser with authorized `StringSession` |
| Celery task queue | Implemented | Separate parsing, filtering, generation, and publication tasks |
| Celery Beat every 30 minutes | Implemented | RSS and Telegram collection schedules |
| AI post generation | Implemented | OpenAI model configured through environment variables |
| Manual generation API | Implemented | `POST /api/generate/` |
| Filtering by source and keywords | Implemented | Checks title, summary, and raw text |
| Language filtering | Not included in the MVP | No explicit language detector; relevance is constrained by configured sources and keywords |
| Duplicate prevention | Implemented | URL, normalized title, and runtime content hash |
| Telegram publication | Implemented | Telethon publisher with publication cooldown |
| Source management API | Implemented | List/create/get/update/delete |
| Keyword management API | Partial | List/create/delete; update is not implemented |
| Post history and errors | Implemented | Post statuses and `/api/posts/errors/` |
| Swagger documentation | Implemented | `/docs` |
| Logging | Implemented | Application and task logging |
| Docker Compose | Implemented | Development environment, not production hardening |
| Automated tests | Not included | Acceptance is performed manually through Swagger |

## Scope and limitations

This is an educational MVP. It does not include production deployment hardening, authentication for the management API, database migrations, or a complete external-service integration test suite.

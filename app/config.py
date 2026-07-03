from pydantic import Field, AliasChoices
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Postgres
    pg_username: str = Field(validation_alias=AliasChoices("PG_USERNAME"))
    pg_password: str = Field(validation_alias=AliasChoices("PG_PASSWORD"))
    pg_url: str = Field(validation_alias=AliasChoices("PG_URL"))
    pg_name: str = Field(validation_alias=AliasChoices("PG_NAME"))

    # Celery broker/backend
    rabbitmq_url: str = Field(validation_alias=AliasChoices("RABBITMQ_URL"))
    redis_url: str = Field(validation_alias=AliasChoices("REDIS_URL"))

    # Telegram (Telethon)
    telegram_api_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("TELEGRAM_API_ID")
    )
    telegram_api_hash: str | None = Field(
        default=None,
        validation_alias=AliasChoices("TELEGRAM_API_HASH")
    )
    telegram_session: str | None = Field(
        default=None,
        validation_alias=AliasChoices("TELEGRAM_SESSION")
    )
    telegram_publish_channel: str | None = Field(
        default=None,
        validation_alias=AliasChoices("TELEGRAM_PUBLISH_CHANNEL")
    )

    # OpenAI
    openai_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("OPENAI_API_KEY")
    )
    openai_model: str = Field(
        default="gpt-4o",
        validation_alias=AliasChoices("OPENAI_MODEL")
    )

    # AutoPublish
    auto_publish_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("AUTO_PUBLISH_ENABLED")
    )
    publish_interval_minutes: int = Field(
        default=60,
        ge=1,
        validation_alias=AliasChoices("PUBLISH_INTERVAL_MINUTES")
    )


    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.pg_username}:{self.pg_password}"
            f"@{self.pg_url}/{self.pg_name}"
        )

    @property
    def sync_database_url(self) -> str:
        return (
            f"postgresql://{self.pg_username}:{self.pg_password}"
            f"@{self.pg_url}/{self.pg_name}"
        )

    @property
    def telegram_client_configured(self) -> bool:
        return all([
            self.telegram_api_id,
            self.telegram_api_hash,
            self.telegram_session,
        ])

    @property
    def telegram_configured(self) -> bool:
        return all([
            self.telegram_client_configured,
            self.telegram_publish_channel,
        ])

    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_api_key and self.openai_api_key.strip())


settings = Settings()

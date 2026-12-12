from functools import lru_cache
from typing import Annotated, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    database_url: str = "sqlite:///./whypoint.db"
    supabase_jwt_secret: str | None = None
    supabase_jwks_url: str | None = None
    dart_api_key: str | None = None
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    llm_provider: Literal["anthropic", "openai"] = "anthropic"
    judge_model: str = "claude-haiku-5-5"
    doc_max_chars: int = 8000
    weaken_alerts_since: str | None = None  # ISO time with offset; parsed in alerts.weaken
    vapid_private_key: str | None = None  # empty = push step off
    vapid_subject: str = "https://whys-invest.vercel.app"
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value):
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()

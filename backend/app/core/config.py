from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List


class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = "postgresql+asyncpg://medverify:medverify_secret@postgres:5432/medverify"

    # Redis / Celery
    REDIS_URL: str = "redis://redis:6379/0"

    # JWT
    JWT_SECRET_KEY: str = "change_me_in_production"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # CORS — plain string (comma-separated or JSON list); List[] triggers JSON parse in env
    BACKEND_CORS_ORIGINS: str = "http://localhost:5173"

    # File storage
    UPLOAD_DIR: str = "/app/uploads"

    # LLM — Groq primary (OpenAI-compatible API)
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    ANTHROPIC_API_KEY: str = ""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True)

    @property
    def cors_origins(self) -> List[str]:
        value = self.BACKEND_CORS_ORIGINS.strip()
        if not value:
            return []
        if value.startswith("["):
            import json

            return json.loads(value)
        return [origin.strip() for origin in value.split(",") if origin.strip()]


settings = Settings()

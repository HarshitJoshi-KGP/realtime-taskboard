import sys

from pydantic import ConfigDict, ValidationInfo, field_validator
from pydantic_settings import BaseSettings

_INSECURE_KEYS = {
    "change-me-in-production-use-openssl-rand-hex-32",
    "super-secret-change-me-in-production-32chars",
    "dev-only-not-for-production-abc123xyz789",
    "secret",
    "changeme",
}


class Settings(BaseSettings):
    model_config = ConfigDict(env_file=".env", case_sensitive=True, extra="ignore")

    PROJECT_NAME: str = "Realtime TaskBoard"
    VERSION: str = "1.5.0"
    API_V1_STR: str = "/api/v1"

    # Set ENV=production to hard-fail when SECRET_KEY is an insecure default.
    # (Declared before SECRET_KEY so the validator below can read it.)
    ENV: str = "development"

    DATABASE_URL: str = "postgresql+asyncpg://taskboard:taskboard@db:5432/taskboard"
    DATABASE_URL_SYNC: str = "postgresql://taskboard:taskboard@db:5432/taskboard"
    REDIS_URL: str = "redis://redis:6379/0"

    SECRET_KEY: str = "change-me-in-production-use-openssl-rand-hex-32"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours

    BACKEND_CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ]

    @field_validator("SECRET_KEY")
    @classmethod
    def secret_key_must_be_changed(cls, v: str, info: ValidationInfo) -> str:
        insecure = v in _INSECURE_KEYS or v.lower().startswith("change-me")
        if not insecure:
            return v
        env = str(info.data.get("ENV", "development")).lower()
        if env in ("production", "prod"):
            print(
                "\nFATAL: SECRET_KEY is an insecure default. "
                "Refusing to start in production. Set SECRET_KEY to a strong random value "
                "(e.g. `openssl rand -hex 32`).\n",
                file=sys.stderr,
            )
            sys.exit(1)
        print(
            "\nWARNING: SECRET_KEY is an insecure default. "
            "Set a strong random value (e.g. `openssl rand -hex 32`) before any real deployment.\n",
            file=sys.stderr,
        )
        return v


settings = Settings()

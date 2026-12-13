from functools import lru_cache
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

PLACEHOLDER = "change-me"


class Settings(BaseSettings):
    # A validation error must not print secrets in the logs.
    model_config = SettingsConfigDict(hide_input_in_errors=True)

    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    postgres_host: str
    postgres_port: int = 5432
    postgres_db: str
    postgres_user: str
    postgres_password: SecretStr

    redis_url: str

    s3_endpoint_url: str
    s3_access_key: SecretStr
    s3_secret_key: SecretStr
    s3_bucket: str = "contents"
    # Trained models, apart from the files that learners open.
    s3_models_bucket: str = "models"
    # Upload limits, checked while the file arrives.
    max_video_bytes: int = 500 * 1024 * 1024
    max_pdf_bytes: int = 50 * 1024 * 1024
    # How long a link to a file works. The player asks for a new one when it expires.
    file_link_seconds: int = 600

    # Address of the application in the browser; used in emails and origin checks.
    public_url: str = "http://localhost:5173"
    extra_origins: list[str] = []
    cookie_secure: bool = True

    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    smtp_starttls: bool = False
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    mail_from: str = "Learning platform <no-reply@example.com>"

    @model_validator(mode="after")
    def refuse_unsafe_production(self) -> Self:
        if self.environment == "production":
            for name in ("postgres_password", "s3_access_key", "s3_secret_key"):
                if PLACEHOLDER in getattr(self, name).get_secret_value():
                    raise ValueError(f"{name} still has its placeholder value")
            if not self.public_url.startswith("https://"):
                raise ValueError("public_url must use https")
            if not self.cookie_secure:
                raise ValueError("cookie_secure must be true")
        return self

    @property
    def allowed_origins(self) -> list[str]:
        return [self.public_url, *self.extra_origins]

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()

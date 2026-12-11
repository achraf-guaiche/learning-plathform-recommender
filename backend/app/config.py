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

    @model_validator(mode="after")
    def refuse_placeholders_in_production(self) -> Self:
        if self.environment == "production":
            for name in ("postgres_password", "s3_access_key", "s3_secret_key"):
                if PLACEHOLDER in getattr(self, name).get_secret_value():
                    raise ValueError(f"{name} still has its placeholder value")
        return self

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

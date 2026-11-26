from functools import lru_cache
from pathlib import Path
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Personal Portfolio CMS API"
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./portfolio.db"
    secret_key: str = "CHANGE-ME-TO-A-LONG-RANDOM-SECRET-KEY"
    access_token_expire_minutes: int = 60 * 8
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080"
    upload_dir: str = "./uploads"
    max_upload_size_mb: int = 12
    admin_email: str | None = None
    admin_password: str | None = None
    public_site_url: str = "http://localhost:8080"

    @field_validator("secret_key")
    @classmethod
    def validate_secret_key(cls, value: str) -> str:
        if len(value) < 32 and value != "CHANGE-ME-TO-A-LONG-RANDOM-SECRET-KEY":
            raise ValueError("SECRET_KEY must be at least 32 characters")
        return value

    @model_validator(mode="after")
    def validate_production_secrets(self):
        if self.environment.lower() == "production":
            if self.secret_key == "CHANGE-ME-TO-A-LONG-RANDOM-SECRET-KEY" or self.secret_key.startswith("replace-with"):
                raise ValueError("Set a unique SECRET_KEY before running in production")
            if len(self.secret_key) < 32:
                raise ValueError("SECRET_KEY must be at least 32 characters in production")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production. Use HTTPS for admin sessions.")
            if "*" in self.cors_origin_list:
                raise ValueError("CORS_ORIGINS cannot contain a wildcard in production")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

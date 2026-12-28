from typing import Any

from pydantic import model_validator
from pydantic_settings import BaseSettings
from pydantic_settings import SettingsConfigDict


class Settings(BaseSettings):
    GITHUB_API_TOKEN: str
    GITHUB_REPOSITORY: str
    PROJECTS_PATH: str
    API_KEYS: list[str] | str
    DB_PATH: str
    APP_URL: str = "http://localhost:8088"
    GPT4F_API_URL: str = "https://g4f.cloud.mattf.one"
    CAPTURE_API_URL: str
    CAPTURE_API_KEY: str
    PORT: int = 8080
    RELOAD: bool = False
    DEBUG: bool = False
    ENABLE_SUBDOMAINS: bool = False
    BASE_DOMAIN: str = "games.h4ks.com"

    # Players log into games with their h4ks account. Leave LOGTO_CLIENT_ID empty to turn login off.
    LOGTO_ISSUER: str = "https://auth.h4ks.com/oidc"
    LOGTO_CLIENT_ID: str = ""
    LOGTO_CLIENT_SECRET: str = ""

    DOCUMENT_MAX_BYTES: int = 32 * 1024
    PLAYER_MAX_BYTES: int = 128 * 1024
    GAME_MAX_BYTES: int = 20 * 1024 * 1024

    # API keys can be a single string or a comma-separated list
    @model_validator(mode="before")
    @classmethod
    def validate_api_keys(cls, model: dict[str, Any]) -> dict[str, Any]:
        v = model.get("API_KEYS")
        if isinstance(v, str):
            model["API_KEYS"] = [key.strip() for key in v.split(",") if key.strip()]
        return model

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()

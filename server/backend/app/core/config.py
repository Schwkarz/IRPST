from pathlib import Path
from typing import Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "Intelligent Route Planner"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.longcat.chat/openai/v1"
    intent_model: str = "LongCat-2.0-Preview"
    chat_model: str = "LongCat-2.0-Preview"
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 4
    data_dir: Path = Field(default=BACKEND_ROOT / "app" / "data")
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]

    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> Any:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


settings = Settings()

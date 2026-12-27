from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    port: int = 8000
    database_url: str = "sqlite+aiosqlite:///./dellivery_ndr.db"

    enable_eval_hooks: bool = True

    tms_base_url: str = "https://d2fx6o52qv8n2b.cloudfront.net"
    tms_api_key: str = ""
    tms_rate_limit_rpm: int = 28
    tms_max_retries: int = 5
    tms_retry_base_delay: float = 0.4

    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    usd_to_inr: float = 85.0
    llm_input_cost_per_1m_usd: float = 0.15
    llm_output_cost_per_1m_usd: float = 0.60

    reminder_timeout_seconds: int = 1800
    tms_poll_interval_seconds: int = 120


@lru_cache
def get_settings() -> Settings:
    return Settings()

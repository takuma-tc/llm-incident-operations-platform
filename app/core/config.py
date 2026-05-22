from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Database ──────────────────────────────────────────────────────────────
    database_url: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/incident_ops"

    # ── LLM ───────────────────────────────────────────────────────────────────
    llm_mode: str = "mock"  # "real" or "mock"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_max_tokens: int = 4096

    # ── Security ──────────────────────────────────────────────────────────────
    api_key: str = "dev-api-key-change-in-production"

    # ── Application ───────────────────────────────────────────────────────────
    app_env: str = "development"
    log_level: str = "INFO"
    allowed_origins: list[str] = ["http://localhost:3000", "http://localhost:8080"]

    # ── BigQuery (optional) ───────────────────────────────────────────────────
    bigquery_project_id: str = ""
    bigquery_dataset_id: str = "incident_ops_analytics"

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def parse_allowed_origins(cls, v: object) -> object:
        # pydantic-settings passes env vars as strings; handle comma-separated format
        if isinstance(v, str) and not v.startswith("["):
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v

    @field_validator("llm_mode")
    @classmethod
    def validate_llm_mode(cls, v: str) -> str:
        if v not in ("real", "mock"):
            raise ValueError("llm_mode must be 'real' or 'mock'")
        return v

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


settings = Settings()

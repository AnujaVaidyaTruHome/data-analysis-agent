from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AGENT_",
        env_file=".env",
        case_sensitive=False,
        extra="ignore",
    )

    database_url: str = Field(default="sqlite:///./data/agent.db")
    log_level: str = Field(default="INFO")

    # LLM provider — auto-detected from whichever key is set if left blank
    llm_provider: str = Field(default="")   # "anthropic" | "gemini"
    llm_model: str = Field(default="gemini-2.5-flash")  # cheap/fast Gemini tier

    # Provider keys — set exactly one
    anthropic_api_key: str = Field(default="")
    gemini_api_key: str = Field(default="")

    # Analytics engine (DuckDB) + file storage
    duckdb_path: str = Field(default="./data/analytics.duckdb")
    upload_dir: str = Field(default="./data/uploads")
    audit_log_path: str = Field(default="./data/audit/audit.log")

    # Query execution
    result_preview_rows: int = Field(default=50)
    sql_max_attempts: int = Field(default=3)

    # Phase 3 — sessions / memory / checkpointing
    history_turns: int = Field(default=6)  # prior turns compacted into history_context
    checkpoint_path: str = Field(default="./data/checkpoints.sqlite")


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings

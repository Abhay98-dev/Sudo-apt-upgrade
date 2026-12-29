from uuid import UUID

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="../.env", extra="ignore")
    database_url: str = "postgresql://localhost/civic"
    migration_database_url: str = ""
    redis_url: str = "redis://127.0.0.1:6379/0"
    supabase_url: str = ""
    storage_service_credential: str = ""
    org_id: UUID = UUID("11111111-1111-4111-8111-111111111111")
    allowed_origins: list[str] = ["http://localhost:5173"]
    ai_enabled: bool = False
    learn_from_closures: bool = True
    auto_route: bool = False
    gemini_api_key: str = ""
    gemini_model: str = ""
    embedding_model: str = ""
    fallback_enabled: bool = False
    fallback_ai_api_key: str = ""
    fallback_ai_model: str = ""
    fallback_ai_base_url: str = ""
    speech_api_key: str = ""
    speech_url: str = ""
    speech_model: str = ""
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_from: str = ""
    smtp_username: str = ""
    smtp_password: str = ""
    provider_timeout: float = Field(12, gt=0, le=60)
    gemini_read_timeout: float = Field(22, gt=0, le=40)
    provider_rpm: int = Field(60, ge=1)
    provider_concurrency: int = Field(2, ge=1, le=16)
    dispatch_url: str = "http://127.0.0.1:8000/mock-api/work-orders"
    category_threshold: float = Field(0.82, ge=0.5, le=1)
    crowd_threshold: int = Field(50, ge=1)
    duplicate_threshold: float = Field(0.85, ge=0.5, le=1)
    information_categories: list[str] = []
    search_radius: int = Field(75, gt=0, le=2000)
    langfuse_enabled: bool = False
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = ""
    judge_trace_url: str = ""
    mock_token: str = ""
    auto_link: bool = False
    auto_resolution: bool = False
    preventive_fraction: float = Field(0.8, gt=0, lt=1)
    match_threshold: float = Field(0.65, gt=0, le=1)
    scan_seconds: int = Field(60, ge=5)


settings = Settings()

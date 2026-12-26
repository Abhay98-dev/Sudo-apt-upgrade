from uuid import UUID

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
    provider_timeout: float = 12


settings = Settings()

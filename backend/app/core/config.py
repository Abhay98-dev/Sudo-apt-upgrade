import ssl
from uuid import UUID

import httpx
from pydantic import BaseModel, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class DemoStatus(BaseModel):
    category: str
    taluka: str
    question: str = Field(min_length=5, max_length=500)
    answer: str = Field(min_length=1, max_length=800)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="../.env", extra="ignore", hide_input_in_errors=True)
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
    gemini_backup_model: str = ""
    embedding_model: str = ""
    local_embedding_model: str = Field("", pattern=r"^[a-zA-Z0-9_.:/-]{0,100}$")
    local_embedding_port: int = Field(11434, ge=1, le=65535)
    demo_status_register: dict[str, DemoStatus] = {}
    simulation_gateway: bool = False
    dispatch_by_channel: bool = False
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
    # WhatsApp through Twilio. Off unless enabled and the auth token is set.
    whatsapp_enabled: bool = False
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_from: str = "whatsapp:+14155238886"
    # The exact webhook URL saved in the Twilio console. Empty: rebuilt from proxy headers.
    whatsapp_webhook_url: str = ""
    whatsapp_sender_rpm: int = 20
    whatsapp_webhook_rpm: int = 1200
    whatsapp_queue: str = "notifications"
    whatsapp_allow_ai: bool = True
    whatsapp_draft_hours: int = 24
    # Tap buttons and list pickers; every one has a plain-text twin that is used when it fails.
    whatsapp_interactive: bool = True
    # Approved Twilio Content Template for updates sent outside the 24-hour reply window.
    twilio_update_content_sid: str = ""
    # Shown to citizens on "My data & privacy" as the person to contact about their data.
    grievance_officer_name: str = "District Grievance Officer"
    grievance_officer_contact: str = ""
    provider_timeout: float = Field(12, gt=0, le=60)
    gemini_read_timeout: float = Field(22, gt=0, le=40)
    ai_request_rpm: int = Field(30, ge=1, le=600)
    provider_rpm: int = Field(60, ge=1)
    provider_concurrency: int = Field(2, ge=1, le=16)
    dispatch_url: str = "http://127.0.0.1:8000/mock-api/work-orders"
    dispatch_allowed_hosts: list[str] = []
    dispatch_ca_file: str = ""
    category_threshold: float = Field(0.82, ge=0.5, le=1)
    category_margin: float = Field(0.08, gt=0, le=1)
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
    ai_weight: float = Field(0.6, ge=0, le=1)
    history_weight: float = Field(0.4, ge=0, le=1)
    decision_threshold: float = Field(0.8, ge=0.5, le=1)
    app_env: str = "production"
    app_time_offset_seconds: int = Field(0, ge=0, le=365 * 86400)

    @model_validator(mode="after")
    def protect_clock(self):
        if self.simulation_gateway and (
            self.app_env != "demo"
            or self.dispatch_url != "http://127.0.0.1:8011/work-orders"
            or not self.dispatch_by_channel
        ):
            raise ValueError(
                "Use the separate loopback receiver only in demo mode with channel routing"
            )
        if self.demo_status_register and (
            self.app_env != "demo"
            or not all(
                k.startswith("DEMO-") and v.answer.strip()
                for k, v in self.demo_status_register.items()
            )
        ):
            raise ValueError("Status fixtures require APP_ENV=demo and DEMO- asset IDs")
        if self.app_time_offset_seconds and self.app_env != "demo":
            raise ValueError("Time simulation requires APP_ENV=demo")
        return self

    scan_seconds: int = Field(60, ge=5)
    # Extension 05. Wait this long for a citizen before each reminder, and send this many.
    reminder_seconds: int = Field(86400, ge=5)
    reminder_limit: int = Field(2, ge=1, le=10)
    slow_request_ms: int = Field(1000, ge=1)
    slow_query_ms: int = Field(500, ge=1)

    @model_validator(mode="after")
    def trusted_dispatch_url(self):
        """MOCK_TOKEN is sent to this address, so it must be this machine or an approved HTTPS host."""
        try:
            url = httpx.URL(self.dispatch_url)
        except httpx.InvalidURL:
            raise ValueError("DISPATCH_URL is not a valid URL") from None
        local = url.host in {"127.0.0.1", "localhost", "::1"}
        approved = url.host in {host.lower() for host in self.dispatch_allowed_hosts}
        if not ((url.scheme == "http" and local) or (url.scheme == "https" and approved)):
            raise ValueError(
                "DISPATCH_URL must be http on this machine, or https on a host in DISPATCH_ALLOWED_HOSTS"
            )
        if url.userinfo or url.query or url.fragment:
            raise ValueError("DISPATCH_URL must not contain credentials, a query or a fragment")
        return self

    @model_validator(mode="after")
    def full_weights(self):
        if abs(self.ai_weight + self.history_weight - 1) > 1e-6:
            raise ValueError("AI_WEIGHT and HISTORY_WEIGHT must add up to 1")
        return self

    @model_validator(mode="after")
    def readable_dispatch_ca(self):
        if self.dispatch_ca_file:
            try:
                ssl.create_default_context(cafile=self.dispatch_ca_file)
            except OSError:
                raise ValueError(
                    "DISPATCH_CA_FILE is not a readable PEM certificate file"
                ) from None
        return self


settings = Settings()

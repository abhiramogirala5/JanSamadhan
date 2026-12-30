from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Jansamadhan API"
    app_env: str = "development"
    debug: bool = True

    # PostgreSQL + PostGIS (psycopg v3) for SQLAlchemy / Alembic
    database_url: str | None = None

    # Optional Supabase REST metadata (when reusing existing Supabase project)
    supabase_url: str | None = None
    supabase_anon_key: str | None = None
    supabase_service_role_key: str | None = None

    # CORS / frontend origin
    frontend_url: str = "http://localhost:3000"

    # Auth / JWT (set JWT_SECRET in .env for production)
    jwt_secret: str = "dev-only-change-me-in-env"
    jwt_expires_hours: int = 168  # 7 days

    # File uploads (local dev storage)
    upload_dir: str = "uploads"
    max_upload_mb: int = 8

    # Conventional ML microservice endpoints (NO LLM APIs)
    text_intelligence_url: str = "http://127.0.0.1:8001"
    clip_service_url: str = "http://127.0.0.1:5001"
    ml_timeout_seconds: float = 5.0
    clip_timeout_seconds: float = 15.0
    text_similarity_threshold: float = 0.93
    enable_image_layer: bool = True

    # Optional Twilio WhatsApp integration (demo scope)
    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_whatsapp_from: str = "whatsapp:+14155238886"

    # Optional Gemini demo fallback (DISABLED by default — keep zero-LLM mode as backup/final)
    enable_gemini_fallback: bool = False
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash-lite"
    gemini_timeout_seconds: float = 8.0

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()

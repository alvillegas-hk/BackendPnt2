from pydantic import field_validator
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    app_env: str = "development"
    app_debug: bool = True
    app_name: str = "GameManager"
    app_version: str = "1.0.0"

    secret_key: str
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    # Obligatoria: definir en .env, ej. postgresql+psycopg://usuario:clave@localhost:5432/gamemanager
    database_url: str

    admin_email: str = "alfredo.villegas.hk@gmail.com"
    admin_username: str = "admin"
    admin_password: str = "admin123"

    log_level: str = "INFO"

    # Orígenes extra para CORS, separados por coma (ej. https://mi-front.vercel.app)
    cors_origins: str = ""

    @field_validator("database_url")
    @classmethod
    def usar_driver_psycopg(cls, v: str) -> str:
        # Neon/Vercel entregan "postgres://" o "postgresql://"; SQLAlchemy necesita el driver psycopg 3.
        if v.startswith("postgres://"):
            v = "postgresql://" + v[len("postgres://"):]
        if v.startswith("postgresql://"):
            v = "postgresql+psycopg://" + v[len("postgresql://"):]
        return v

    class Config:
        env_file = ".env"
        case_sensitive = False


@lru_cache()
def get_settings() -> Settings:
    return Settings()

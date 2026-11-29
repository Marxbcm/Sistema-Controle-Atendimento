from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Configuração da aplicação carregada de variáveis de ambiente e .env."""

    app_name: str = "Sistema de Controle de Atendimento"
    app_version: str = "1.0.0"
    environment: str = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    secret_key: str = "dev-insecure-change-me"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    database_url: str = (
        "mysql+pymysql://atendimento:atendimento@127.0.0.1:3306/"
        "controle_atendimento?charset=utf8mb4"
    )
    database_echo: bool = False
    auto_create_tables: bool = False
    seed_on_start: bool = False

    timezone: str = "America/Sao_Paulo"
    expediente_inicio: str = "07:00"
    expediente_fim: str = "17:00"
    recall_interval_seconds: int = 60
    sla_sp_minutes: int = 15

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    totem_rate_limit_per_minute: int = 12
    login_rate_limit_per_minute: int = 10
    login_max_attempts: int = 5
    login_lockout_minutes: int = 15

    enable_scheduler: bool = True
    scheduler_interval_seconds: int = 15

    seed_gestor_nome: str = "Gestor do Laboratório"
    seed_gestor_login: str = "gestor"
    seed_gestor_password: str = "Gestor@123"
    seed_atendente_nome: str = "Atendente Padrão"
    seed_atendente_login: str = "atendente"
    seed_atendente_password: str = "Atendente@123"
    seed_counters: str = "1,2,3"

    simulation_enabled: bool = True
    simulation_interval_seconds: int = 20

    metrics_enabled: bool = True
    otel_enabled: bool = False
    otel_service_name: str = "controle-atendimento"
    otel_exporter_endpoint: str = ""

    frontend_dist: str = str(PROJECT_ROOT / "frontend" / "dist")
    serve_frontend: bool = True

    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def seed_counter_numbers(self) -> list[int]:
        numbers: list[int] = []
        for item in self.seed_counters.split(","):
            item = item.strip()
            if item.isdigit():
                numbers.append(int(item))
        return numbers or [1, 2, 3]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

"""Configuració central (pydantic-settings). Variables d'entorn o fitxer `.env` a l'arrel."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[4]  # .../DADA


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # demo = fixtures locals, sense xarxa · live = fonts reals
    dada_mode: Literal["demo", "live"] = "demo"
    database_url: str = f"sqlite:///{(ROOT / 'data' / 'dada.db').as_posix()}"

    config_dir: Path = ROOT / "config"
    fixtures_dir: Path = ROOT / "data" / "fixtures"
    cache_dir: Path = ROOT / "data" / "cache"

    # Capa d'IA (Bloc 2)
    ai_provider: Literal["rules", "ollama", "openai_compatible", "anthropic"] = "rules"
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None

    # Ingesta
    ingest_interval_minutes: int = 15
    http_timeout_s: float = 15.0
    http_user_agent: str = "DADA/0.1 (eina local de recerca; lector RSS)"
    # Descobriment de portades sense RSS (Público): espera mínima entre peticions i màxim d'articles per execució
    discovery_min_delay_s: float = 5.0
    discovery_max_articles: int = 15

    # RGPD: retenció (dies). Titulars; textos enganxats i afirmacions verificades (poden contenir dades personals); registre d'IA
    retention_days: int = 90
    segment_retention_days: int = 30
    ai_log_retention_days: int = 365

    cors_origins: list[str] = ["http://localhost:5180", "http://127.0.0.1:5180"]

    @property
    def is_demo(self) -> bool:
        return self.dada_mode == "demo"


@lru_cache
def get_settings() -> Settings:
    return Settings()

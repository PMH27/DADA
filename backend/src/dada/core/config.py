"""Configuració central (pydantic-settings). Variables d'entorn o fitxer `.env` a l'arrel."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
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

    # Validador de notícies i vídeos (Fase 2, ADR 0010)
    validator_user_agent: str = "DADA/0.1 (eina local de recerca; validador de noticies a peticio de l'usuari)"  # ASCII: capçalera HTTP
    validator_min_delay_s: float = 3.0  # espera mínima entre peticions al mateix host (a més del Crawl-delay)
    validator_max_page_bytes: int = 2_000_000
    validator_max_input_chars: int = 400_000  # transcripcions o textos enganxats/pujats
    # Només «none» (transcripció manual/pujada + mock de demo). Un adaptador automàtic de YouTube requereix auditoria guardian i ADR.
    youtube_transcript_backend: Literal["none"] = "none"
    # El cos d'articles/transcripcions de tercers NO surt de la màquina: amb un proveïdor LLM remot el validador usa «rules»
    validator_allow_remote_llm: bool = False

    # RGPD: retenció (dies). Titulars; textos enganxats i afirmacions verificades (poden contenir dades personals); registre d'IA
    retention_days: int = 90
    segment_retention_days: int = 30
    ai_log_retention_days: int = 365

    cors_origins: list[str] = ["http://localhost:5180", "http://127.0.0.1:5180"]

    @field_validator("http_user_agent", "validator_user_agent")
    @classmethod
    def _ascii_user_agent(cls, v: str) -> str:
        if not v.isascii() or not v.strip():
            raise ValueError("el User-Agent ha de ser ASCII (és una capçalera HTTP) i no pot ser buit")
        return v

    @property
    def is_demo(self) -> bool:
        return self.dada_mode == "demo"


@lru_cache
def get_settings() -> Settings:
    return Settings()

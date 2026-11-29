"""Configuració central (pydantic-settings). Variables d'entorn o fitxer `.env` a l'arrel."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[4]  # .../DADA

# Railway fa els healthchecks amb aquest `Host`; en desplegament remot s'accepta sempre (no exposa res més que /api/health).
HEALTHCHECK_HOSTS = ("healthcheck.railway.app",)
LOCAL_ORIGINS = ["http://localhost:5180", "http://127.0.0.1:5180"]


def _split_list(value: object) -> object:
    """Accepta una llista JSON (`["a","b"]`) o separada per comes (`a,b`) a les variables d'entorn."""
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text.startswith("["):
            return json.loads(text)
        return [part.strip() for part in text.split(",") if part.strip()]
    return value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # demo = fixtures locals, sense xarxa · live = fonts reals
    dada_mode: Literal["demo", "live"] = "demo"
    # local = una persona al seu ordinador (guarda per `Host` local) · remote = servidor accessible per Internet (ADR 0011):
    # exigeix ADMIN_TOKEN, APP_SECRET, CORS_ORIGINS https i ALLOWED_HOSTS, i falla en arrencar si falten.
    dada_deployment: Literal["local", "remote"] = "local"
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
    ingest_on_startup: bool = True  # live: primera passada en arrencar (els tests la desactiven: no hi ha xarxa real)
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
    # Còpies de seguretat de la BD SQLite (diàries, després de la purga): quantes se'n guarden i on (per defecte, `<carpeta de la BD>/backups`)
    backup_keep: int = 7
    backup_dir: Path | None = None

    # Orígens del frontend (separats per comes o llista JSON). Sense barra final: `https://dada-opal.vercel.app`.
    cors_origins: Annotated[list[str], NoDecode] = LOCAL_ORIGINS
    # `Host` acceptats en remot (separats per comes), p. ex. `dada-api.up.railway.app`.
    allowed_hosts: Annotated[list[str], NoDecode] = []

    # --- Desplegament remot (ADR 0011) ---
    # Token d'administració (Bearer): purga, ingesta, revisió de contradiccions, registre d'IA, captura. En local és opcional.
    admin_token: SecretStr | None = None
    # Secret per signar les claus d'accés als informes i evidències (HMAC); cap dada no es desxifra amb ell.
    app_secret: SecretStr | None = None
    # Descàrrega d'URL al validador: auto = oberta en local i tancada en remot · off · token (cal ADMIN_TOKEN) · on (només local).
    validator_url_fetch: Literal["auto", "off", "token", "on"] = "auto"
    rate_limit_per_minute: int = 20  # POST d'anàlisi per IP (només remot)
    url_fetch_rate_per_minute: int = 5  # descàrregues d'URL per IP (només remot)
    url_fetch_max_concurrent: int = 2  # descàrregues simultànies al servidor (només remot)
    max_body_bytes: int = 2_500_000  # mida màxima d'una petició (només remot)
    validator_fetch_deadline_s: float = 45.0  # temps total màxim d'una descàrrega d'URL (remot; en local no hi ha límit total)
    validator_max_wait_s: float | None = None  # espera de cortesia màxima abans d'abandonar (per defecte 15 s en remot i 120 s en local)

    # --- Transcripció automàtica (ADR 0015) ---
    # B: fitxer d'àudio/vídeo → Speechmatics (regió UE). Sense clau, l'opció no apareix. L'àudio no es desa mai.
    speechmatics_api_key: SecretStr | None = None
    speechmatics_base_url: str = "https://eu1.asr.api.speechmatics.com/v2"
    transcription_max_upload_bytes: int = 500_000_000  # Speechmatics accepta < 1 GB
    # C: enllaços (YouTube…) → l'ordinador de la persona, que es connecta amb aquest token (≥ 24 caràcters, diferent de l'admin)
    worker_token: SecretStr | None = None
    worker_lease_s: int = 30 * 60  # si el treballador no torna res en aquest temps, la feina torna a la cua
    # IA local (ADR 0017): «auto» = encua feines per al model de l'ordinador quan hi ha WORKER_TOKEN; «off» = mai
    local_ai: Literal["auto", "off"] = "auto"
    # IA del Cercador (ADR 0018): API compatible amb OpenAI (per defecte Groq, pla gratuït), separada d'AI_PROVIDER
    angle_ai_base_url: str = "https://api.groq.com/openai/v1"
    angle_ai_api_key: SecretStr | None = None
    angle_ai_model: str | None = None
    angle_ai_reasoning_effort: Literal["low", "medium", "high"] | None = None  # només per a models que raonen (gpt-oss)
    angle_ai_daily_requests: int = 200  # peticions al dia (anàlisi de titulars + ampliació de consultes)
    angle_ai_per_minute: int = 20
    angle_ai_batch: int = 20  # titulars per petició
    angle_ai_interval_minutes: int = 10
    search_rate_per_minute: int = 30  # cerques per IP i minut (només remot)
    transcription_result_hours: int = 24  # després, el text de la transcripció s'esborra (RGPD, drets d'autor)

    @field_validator("cors_origins", "allowed_hosts", mode="before")
    @classmethod
    def _lists_from_env(cls, v: object) -> object:
        return _split_list(v)

    @field_validator("cors_origins")
    @classmethod
    def _clean_origins(cls, v: list[str]) -> list[str]:
        return [o.rstrip("/") for o in v]  # l'`Origin` del navegador mai porta barra final

    @field_validator("allowed_hosts")
    @classmethod
    def _clean_hosts(cls, v: list[str]) -> list[str]:
        return [h.strip().lower() for h in v if h.strip()]

    @field_validator("http_user_agent", "validator_user_agent")
    @classmethod
    def _ascii_user_agent(cls, v: str) -> str:
        if not v.isascii() or not v.strip():
            raise ValueError("el User-Agent ha de ser ASCII (és una capçalera HTTP) i no pot ser buit")
        return v

    @model_validator(mode="after")
    def _check_remote(self) -> Settings:
        if self.validator_url_fetch == "on" and self.is_remote and not self.is_demo:
            raise ValueError("VALIDATOR_URL_FETCH=on no es permet en remot amb DADA_MODE=live: usa «token» o «off» (SSRF)")
        if self.validator_url_fetch == "token" and self.admin_token is None:
            raise ValueError("VALIDATOR_URL_FETCH=token requereix ADMIN_TOKEN")
        if self.worker_token is not None:
            w = self.worker_token.get_secret_value()
            if len(w) < 24:
                raise ValueError("WORKER_TOKEN ha de tenir com a mínim 24 caràcters")
            if self.admin_token is not None and w == self.admin_token.get_secret_value():
                raise ValueError("WORKER_TOKEN no pot ser el mateix que ADMIN_TOKEN (l'ordinador no ha de tenir permisos d'administració)")
        if not self.is_remote:
            return self
        problems: list[str] = []
        if self.admin_token is None or len(self.admin_token.get_secret_value()) < 24:
            problems.append("ADMIN_TOKEN (≥ 24 caràcters)")
        if self.app_secret is None or len(self.app_secret.get_secret_value()) < 24:
            problems.append("APP_SECRET (≥ 24 caràcters)")
        if not self.allowed_hosts:
            problems.append("ALLOWED_HOSTS (el domini públic de l'API)")
        bad = [o for o in self.cors_origins if urlsplit(o).scheme != "https" or not urlsplit(o).hostname]
        if not self.cors_origins or bad:
            problems.append("CORS_ORIGINS amb orígens https (el domini del frontend)")
        if problems:
            raise ValueError("DADA_DEPLOYMENT=remote necessita: " + "; ".join(problems))
        return self

    @property
    def is_demo(self) -> bool:
        return self.dada_mode == "demo"

    @property
    def is_remote(self) -> bool:
        return self.dada_deployment == "remote"

    @property
    def url_fetch_mode(self) -> Literal["on", "token", "off"]:
        """Qui pot demanar al servidor que descarregui una URL. En demo no hi ha xarxa (fixtures): sempre «on»."""
        if self.is_demo:
            return "on"
        if self.validator_url_fetch == "auto":
            return "off" if self.is_remote else "on"
        return self.validator_url_fetch

    @property
    def courtesy_wait_cap_s(self) -> float:
        return self.validator_max_wait_s if self.validator_max_wait_s is not None else (15.0 if self.is_remote else 120.0)

    @property
    def trusted_hosts(self) -> list[str]:
        return [*self.allowed_hosts, *HEALTHCHECK_HOSTS]


@lru_cache
def get_settings() -> Settings:
    return Settings()

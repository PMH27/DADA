"""Base dels connectors de fonts oficials: models, memòria cau en disc i client HTTP.

Principi anti-al·lucinació: les xifres oficials surten SEMPRE d'aquí (mai d'un LLM). Cada resultat porta
la font, la URL consultada i el moment de la consulta; si la dada ve de la memòria cau o és simulada, es diu.
"""

import hashlib
import json
import logging
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from dada.core.config import Settings

log = logging.getLogger(__name__)

Frequency = Literal["monthly", "quarterly", "annual"]


class ConnectorError(RuntimeError):
    """No s'ha pogut obtenir la dada oficial (xarxa, format inesperat, sèrie inexistent...)."""


class IndicatorDef(BaseModel):
    """Entrada de `config/indicators.yaml`: relaciona una mètrica+territori amb una sèrie oficial."""

    id: str
    name: str
    metric: str  # clau canònica (atur, ipc, poblacio, deute_public...)
    territory: str  # nom canònic (Espanya, Catalunya, UE-27)
    source: Literal["ine", "idescat", "eurostat", "bde"]
    series_id: str
    params: dict[str, str] = {}
    unit: str  # "%", "% PIB", "persones"
    kind: Literal["rate", "level"]  # taxa (diferència en punts) o nivell (diferència relativa)
    frequency: Frequency
    human_url: str  # pàgina oficial per consultar la sèrie
    live: bool = True  # False = només fixtures (no s'ha pogut verificar un endpoint real)
    note: str | None = None
    scale: float = 1.0  # factor per passar el valor publicat a `unit` (p. ex. l'EPA dona milers de persones → 1000)


class DataPoint(BaseModel):
    period: str  # "2026T3" (trimestral) · "2026-09" (mensual) · "2025" (anual)
    value: float


class SeriesResult(BaseModel):
    indicator_id: str
    source: str
    series_id: str
    name: str
    unit: str
    frequency: Frequency
    points: list[DataPoint]  # ordre cronològic ascendent
    api_url: str
    human_url: str
    queried_at: datetime
    simulated: bool = False
    from_cache: bool = False
    stale: bool = False  # cau caducada servida perquè la font no responia


class NormRecord(BaseModel):
    source: Literal["boe", "dogc"]
    identifier: str
    rank: str  # Llei, Decret, Real Decreto...
    number: str  # "12/2023"
    title: str
    date: str  # data de la disposició (ISO yyyy-mm-dd)
    published: str | None = None
    in_force: bool | None = None
    url: str


class NormResult(BaseModel):
    query: str
    records: list[NormRecord]
    api_urls: list[str]
    queried_at: datetime
    simulated: bool = False
    from_cache: bool = False
    stale: bool = False


def now_utc() -> datetime:
    return datetime.now(UTC)


class OfficialCache:
    """Memòria cau en disc (JSON) amb TTL. Si la font cau, es pot servir la còpia caducada (marcada `stale`)."""

    def __init__(self, directory: Path):
        self._dir = directory
        self._dir.mkdir(parents=True, exist_ok=True)

    def _file(self, key: str) -> Path:
        return self._dir / (hashlib.sha1(key.encode()).hexdigest()[:20] + ".json")

    def get(self, key: str) -> tuple[Any, float] | None:
        f = self._file(key)
        if not f.exists():
            return None
        try:
            blob = json.loads(f.read_text(encoding="utf-8"))
            return blob["payload"], blob["fetched_at"]
        except (OSError, ValueError, KeyError):
            return None

    def set(self, key: str, payload: Any) -> None:
        self._file(key).write_text(
            json.dumps({"fetched_at": time.time(), "payload": payload}, ensure_ascii=False), encoding="utf-8"
        )


class HttpConnector:
    """Connector amb xarxa: GET JSON amb timeout, memòria cau i servei de còpia caducada si la font falla."""

    source: str = ""
    ttl_seconds: int = 12 * 3600

    def __init__(self, settings: Settings, cache: OfficialCache | None = None, client: httpx.Client | None = None):
        self._settings = settings
        self._cache = cache or OfficialCache(settings.cache_dir / "official")
        self._client = client

    def _http(self) -> httpx.Client:
        return self._client or httpx.Client(
            timeout=self._settings.http_timeout_s,
            headers={"User-Agent": self._settings.http_user_agent, "Accept": "application/json"},
            follow_redirects=True,
        )

    def get_json(self, url: str, params: dict[str, Any] | None = None, ttl: int | None = None) -> tuple[Any, bool, bool, str]:
        """Retorna (json, from_cache, stale, url_complet)."""
        key = url + "?" + json.dumps(params or {}, sort_keys=True)
        cached = self._cache.get(key)
        ttl = self.ttl_seconds if ttl is None else ttl
        if cached and time.time() - cached[1] < ttl:
            return cached[0], True, False, _full_url(url, params)
        client = self._http()
        try:
            r = client.get(url, params=params)
            r.raise_for_status()
            data = json.loads(r.content.decode("utf-8", errors="replace"))  # algunes fonts no són UTF-8 net
        except (httpx.HTTPError, ValueError) as exc:
            if cached:
                log.warning("%s: font no disponible (%s); es serveix la memòria cau caducada", self.source, exc)
                return cached[0], True, True, _full_url(url, params)
            raise ConnectorError(f"{self.source}: no s'ha pogut consultar {url} ({type(exc).__name__}: {exc})") from exc
        finally:
            if self._client is None:
                client.close()
        self._cache.set(key, data)
        return data, False, False, _full_url(url, params)

    def fetch_series(self, ind: IndicatorDef, last_n: int = 8) -> SeriesResult:
        raise ConnectorError(f"{self.source}: aquest connector no ofereix sèries")


def _full_url(url: str, params: dict[str, Any] | None) -> str:
    return str(httpx.URL(url, params=params)) if params else url


def period_label(year: int, month: int | None, frequency: Frequency) -> str:
    if frequency == "annual" or month is None:
        return str(year)
    if frequency == "quarterly":
        return f"{year}T{(month - 1) // 3 + 1}"
    return f"{year}-{month:02d}"


class SeriesBuilder(BaseModel):
    """Ajuda per construir un SeriesResult comú a tots els connectors."""

    ind: IndicatorDef
    api_url: str
    points: list[DataPoint] = Field(default_factory=list)
    from_cache: bool = False
    stale: bool = False
    simulated: bool = False

    def build(self, last_n: int) -> SeriesResult:
        pts = sorted(self.points, key=lambda p: p.period)[-last_n:]
        if not pts:
            raise ConnectorError(f"{self.ind.source}: la sèrie {self.ind.series_id} no ha retornat cap dada")
        return SeriesResult(
            indicator_id=self.ind.id, source=self.ind.source, series_id=self.ind.series_id, name=self.ind.name,
            unit=self.ind.unit, frequency=self.ind.frequency, points=pts, api_url=self.api_url,
            human_url=self.ind.human_url, queried_at=now_utc(), simulated=self.simulated,
            from_cache=self.from_cache, stale=self.stale,
        )

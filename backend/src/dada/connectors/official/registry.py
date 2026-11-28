"""Catàleg d'indicadors i accés unificat (gateway) a les fonts oficials, en mode demo (fixtures) o live."""

import json
import logging
import re
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import yaml

from dada.connectors.official.base import (
    ConnectorError,
    DataPoint,
    HttpConnector,
    IndicatorDef,
    NormRecord,
    NormResult,
    SeriesResult,
    now_utc,
)
from dada.connectors.official.bde import BdeConnector
from dada.connectors.official.eurostat import EurostatConnector
from dada.connectors.official.idescat import IdescatConnector
from dada.connectors.official.ine import IneConnector
from dada.connectors.official.norms import BoeConnector, DogcConnector
from dada.core.config import Settings, get_settings

log = logging.getLogger(__name__)

_RANK_FAMILY = {  # llei/ley, decret/decreto... comparen igual
    "llei": "llei", "ley": "llei", "llei organica": "llei organica", "ley organica": "llei organica",
    "decret": "decret", "decreto": "decret", "reial decret": "decret", "real decreto": "decret",
    "decret llei": "decret llei", "reial decret llei": "decret llei", "real decreto ley": "decret llei",
}


@lru_cache
def _load_indicators(config_dir: str) -> tuple[IndicatorDef, ...]:
    raw = yaml.safe_load((Path(config_dir) / "indicators.yaml").read_text(encoding="utf-8"))
    return tuple(IndicatorDef.model_validate(i) for i in raw["indicators"])


def load_indicators(settings: Settings | None = None) -> list[IndicatorDef]:
    return list(_load_indicators(str((settings or get_settings()).config_dir)))


def _family(rank: str) -> str:
    key = rank.lower().replace("-", " ").replace("á", "a").replace("à", "a").replace("ó", "o").replace("ò", "o")
    return _RANK_FAMILY.get(" ".join(key.split()), key)


class FixtureConnector:
    """Mode demo: lletura de `data/fixtures/official/*.json` (sense xarxa)."""

    def __init__(self, fixtures_dir: Path):
        self._dir = fixtures_dir / "official"

    def _series_blob(self) -> dict:
        return json.loads((self._dir / "series.json").read_text(encoding="utf-8"))

    def fetch_series(self, ind: IndicatorDef, last_n: int = 8) -> SeriesResult:
        blob = self._series_blob()
        rows = blob["series"].get(ind.id)
        if not rows:
            raise ConnectorError(f"fixtures: no hi ha dades simulades per a {ind.id}")
        return SeriesResult(
            indicator_id=ind.id, source=ind.source, series_id=ind.series_id, name=ind.name, unit=ind.unit,
            frequency=ind.frequency, points=[DataPoint(period=p, value=float(v)) for p, v in rows][-last_n:],
            api_url=f"fixture://official/series.json#{ind.id}", human_url=ind.human_url, queried_at=now_utc(),
            simulated=True,
        )

    def lookup_norm(self, rank: str, number: str) -> NormResult:
        blob = json.loads((self._dir / "norms.json").read_text(encoding="utf-8"))
        recs = [NormRecord.model_validate(r) for r in blob["records"]
                if r["number"] == number and _family(r["rank"]) == _family(rank)]
        return NormResult(query=f"{rank} {number}", records=recs, api_urls=["fixture://official/norms.json"],
                          queried_at=now_utc(), simulated=False)


# Antiguitat màxima de l'última dada (des del final del seu període) abans de considerar la sèrie congelada.
# Inclou el retard normal de publicació: l'EPA d'un trimestre surt ~4 setmanes després; l'IPC, ~2 setmanes.
MAX_AGE = {"monthly": timedelta(days=120), "quarterly": timedelta(days=200), "annual": timedelta(days=800)}


def period_end(period: str) -> date | None:
    """Últim dia del període: «2026T3» → 30-09-2026 · «2026-10» → 31-10-2026 · «2025» → 31-12-2025."""
    if m := re.fullmatch(r"(\d{4})T([1-4])", period):
        y, q = int(m[1]), int(m[2])
        return (date(y + 1, 1, 1) if q == 4 else date(y, 3 * q + 1, 1)) - timedelta(days=1)
    if m := re.fullmatch(r"(\d{4})-(\d{2})", period):
        y, mo = int(m[1]), int(m[2])
        return (date(y + 1, 1, 1) if mo == 12 else date(y, mo + 1, 1)) - timedelta(days=1)
    if m := re.fullmatch(r"(\d{4})", period):
        return date(int(m[1]), 12, 31)
    return None


def check_fresh(res: SeriesResult, frequency: str, today: date | None = None) -> None:
    """Una sèrie que l'organisme ha deixat d'actualitzar no pot generar veredictes: sense dada recent, «No verificable»."""
    if not res.points:
        return
    end = period_end(res.points[-1].period)
    limit = MAX_AGE.get(frequency)
    today = today or datetime.now(UTC).date()
    if end and limit and today - end > limit:
        raise ConnectorError(
            f"{res.source}: la sèrie {res.series_id} no s'actualitza des de {res.points[-1].period} "
            "(possiblement substituïda per una de nova); no es fa servir per evitar un veredicte amb dades antigues"
        )


class OfficialGateway:
    """Punt únic d'accés del pipeline a les fonts oficials."""

    def __init__(self, settings: Settings | None = None, connectors: dict[str, HttpConnector] | None = None):
        self._s = settings or get_settings()
        self._fixture = FixtureConnector(self._s.fixtures_dir)
        self._http: dict[str, HttpConnector] = connectors or {}

    def _conn(self, source: str) -> HttpConnector:
        if source not in self._http:
            cls = {"ine": IneConnector, "idescat": IdescatConnector, "eurostat": EurostatConnector,
                   "bde": BdeConnector, "boe": BoeConnector, "dogc": DogcConnector}[source]
            self._http[source] = cls(self._s)
        return self._http[source]

    def fetch_series(self, ind: IndicatorDef, last_n: int = 8) -> SeriesResult:
        if self._s.is_demo:
            return self._fixture.fetch_series(ind, last_n)
        if not ind.live:
            raise ConnectorError(f"{ind.id}: sense endpoint real verificat; només disponible en mode demo")
        res = self._conn(ind.source).fetch_series(ind, last_n)
        check_fresh(res, ind.frequency)
        return res

    def lookup_norm(self, rank: str, number: str) -> NormResult:
        if self._s.is_demo:
            return self._fixture.lookup_norm(rank, number)
        records: list[NormRecord] = []
        urls: list[str] = []
        errors: list[str] = []
        flags = {"from_cache": True, "stale": False}
        for src in ("boe", "dogc"):
            try:
                res = self._conn(src).lookup(rank, number)  # type: ignore[attr-defined]
            except ConnectorError as exc:  # una font pot no conèixer aquest rang (p. ex. «Llei» del Parlament vs Cortes)
                errors.append(str(exc))
                continue
            records += res.records
            urls += res.api_urls
            flags["from_cache"] &= res.from_cache
            flags["stale"] |= res.stale
        if not urls:
            raise ConnectorError("; ".join(errors) or "cap font de normativa disponible")
        return NormResult(query=f"{rank} {number}", records=records, api_urls=urls, queried_at=now_utc(), **flags)

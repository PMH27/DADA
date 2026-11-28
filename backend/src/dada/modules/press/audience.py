"""Font «audiència» de la classificació automàtica de mitjans (ADR 0016).

Ideologia mitjana (0 esquerra – 10 dreta) i posició Espanya–Catalunya (0–10) de qui s'informa de política amb cada mitjà, segons les
microdades obertes del Baròmetre d'Opinió Política del CEO. Valor a l'eix = (mitjana del mitjà − mitjana de la població) × escala.
És una mesura de **qui llegeix** el mitjà, no del contingut: per això només és una de les fonts.
"""

from __future__ import annotations

import csv
import json
import logging
import math
import time
from collections.abc import Iterable
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import httpx
import yaml

from dada.core.config import Settings

log = logging.getLogger(__name__)
CACHE_DAYS = 30  # el Baròmetre es publica unes tres vegades l'any


@lru_cache(maxsize=4)
def load_audience_config(config_dir: Path) -> dict:
    return yaml.safe_load((config_dir / "audience_ceo.yaml").read_text(encoding="utf-8"))


def _num(raw: str | None, lo: float = 0, hi: float = 10) -> float | None:
    try:
        v = float(str(raw).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return v if lo <= v <= hi else None


def aggregate(rows: Iterable[dict], cfg: dict, min_year: int) -> dict:
    """Respostes del CEO → mitjanes ponderades per mitjà i de la població (cada persona compta un cop per mitjà)."""
    cols = cfg["columns"]
    wanted = {slug: set(labels) for slug, labels in cfg["outlets"].items()}
    acc = {slug: [0.0, 0.0, 0.0, 0.0, 0] for slug in wanted}
    base = [0.0, 0.0, 0.0, 0.0]
    total = 0
    years: set[int] = set()
    for r in rows:
        year = _num(r.get(cols["year"]), 1900, 2100)
        if year is None or year < min_year:
            continue
        total += 1
        years.add(int(year))
        w = _num(r.get(cols["weight"]), 0, 1000) or 1.0
        ide, nac = _num(r.get(cols["ideol"])), _num(r.get(cols["nacional"]))
        if ide is not None:
            base[0] += w * ide
            base[1] += w
        if nac is not None:
            base[2] += w * nac
            base[3] += w
        seen = {(r.get(c) or "").strip() for c in cols["media"]}
        for slug, labels in wanted.items():
            if seen & labels:
                a = acc[slug]
                a[4] += 1
                if ide is not None:
                    a[0] += w * ide
                    a[1] += w
                if nac is not None:
                    a[2] += w * nac
                    a[3] += w
    if not base[1] or not base[3]:
        raise ValueError("Les microdades no tenen respostes vàlides per a aquests anys.")
    return {
        "computed_at": datetime.now(UTC).date().isoformat(), "years": sorted(years),
        "baseline": {"ideol": round(base[0] / base[1], 3), "esp_cat": round(base[2] / base[3], 3), "respostes": total},
        "outlets": {
            slug: {"n": a[4], "ideol": round(a[0] / a[1], 3) if a[1] else None, "esp_cat": round(a[2] / a[3], 3) if a[3] else None}
            for slug, a in acc.items()
        },
    }


def _round(x: float) -> int:
    r = math.floor(abs(x) + 0.5)
    return max(-3, min(3, r if x >= 0 else -r))


def axis_value(snapshot: dict, slug: str, axis: str, cfg: dict) -> dict | None:
    """{value, n, mean, baseline} per a un mitjà i un eix, o None si no hi és o té massa poques respostes."""
    entry = (snapshot.get("outlets") or {}).get(slug)
    if not entry or entry.get("n", 0) < cfg.get("min_n", 30):
        return None
    key = "ideol" if axis == "esquerra_dreta" else "esp_cat"
    mean, base = entry.get(key), (snapshot.get("baseline") or {}).get(key)
    if mean is None or base is None:
        return None
    return {"value": _round((mean - base) * float(cfg.get("scale", 1.2))), "n": entry["n"], "mean": mean, "baseline": base}


def _cache_file(settings: Settings) -> Path:
    return settings.cache_dir / "audience" / "ceo_bop.json"


def snapshot(settings: Settings) -> tuple[dict, str]:
    """(instantània, origen). Live: la calculada el darrer mes (si n'hi ha); si no, la instantània versionada del repositori."""
    if not settings.is_demo:
        f = _cache_file(settings)
        if f.exists():
            try:
                return json.loads(f.read_text(encoding="utf-8")), "CEO (calculat " + f.name + ")"
            except ValueError:
                pass
    data = json.loads((settings.fixtures_dir / "audience" / "ceo_bop.json").read_text(encoding="utf-8"))
    return data, "CEO (instantània del " + data.get("computed_at", "?") + ")"


def refresh(settings: Settings, client: httpx.Client | None = None, *, force: bool = False) -> dict | None:
    """Live: baixa en flux les microdades (≈ 300 MB, CSV `;` en Windows-1252) i en desa només les mitjanes. Un cop al mes."""
    if settings.is_demo:
        return None
    f = _cache_file(settings)
    if not force and f.exists() and time.time() - f.stat().st_mtime < CACHE_DAYS * 86400:
        return None
    cfg = load_audience_config(settings.config_dir)
    min_year = datetime.now(UTC).year - int(cfg.get("years_back", 3)) + 1
    own = client is None
    client = client or httpx.Client(timeout=httpx.Timeout(60.0, read=300.0), follow_redirects=True,
                                    headers={"User-Agent": settings.http_user_agent})
    try:
        with client.stream("GET", cfg["url"]) as r:
            r.raise_for_status()
            r.encoding = "cp1252"  # el CSV del CEO no és UTF-8
            data = aggregate(csv.DictReader(r.iter_lines(), delimiter=";"), cfg, min_year)
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("No s'han pogut actualitzar les dades d'audiència del CEO: %s", exc)
        return None
    finally:
        if own:
            client.close()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data

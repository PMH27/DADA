"""Proposta AUTOMÀTICA de classificació de mitjans (ADR 0014).

Dues famílies de senyals, independents i visibles per separat:
- **Wikidata:** alineació política (P1387), ideologia (P1142) i propietaris (P127, P749) de l'element del mitjà.
- **Text de DADA:** expressions marcades políticament (`config/classification_signals.yaml`) als titulars i entradetes desats.

La proposta MAI no es desa a `config/outlets/*.yaml`, mai no canvia l'`estat` (provisional/revisat) i sempre porta
«proposta automàtica — pendent de revisió humana». La decisió és d'una persona (regla del projecte i AI Act, supervisió humana).
No hi intervé cap IA generativa: és un càlcul determinista i reproduïble.
"""

from __future__ import annotations

import csv
import io
import logging
import math
import re
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel
from sqlmodel import Session, col, select

from dada.connectors.official.base import ConnectorError, HttpConnector
from dada.core.config import Settings, get_settings
from dada.core.text import normalize
from dada.domain.models import Article, Outlet
from dada.modules.press.catalog import OutletConfig, load_outlet_configs

log = logging.getLogger(__name__)

NOTICE = "proposta automàtica — pendent de revisió humana"
METHOD = (
    "Càlcul determinista (sense IA generativa): Wikidata (P1387/P1142) i lèxic marcat als titulars i entradetes desats. "
    "És un indici amb proves, no una classificació: la decideix una persona."
)
AXES = ("esquerra_dreta", "nacional")
LEVELS = ("sense prou dades", "baixa", "mitjana", "alta")
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
CACHE_S = 15 * 60


# --- esquemes ---------------------------------------------------------------------------------------------------------

class TermEvidence(BaseModel):
    term: str
    side: int  # -1 / +1, com l'eix
    articles: int
    why: str


class ExampleOut(BaseModel):
    title: str
    url: str
    published_at: datetime
    term: str


class TextSignal(BaseModel):
    value: int | None
    score: float
    hits: int
    articles: int
    confidence: str
    evidence: list[TermEvidence]
    examples: list[ExampleOut]


class WikidataMatch(BaseModel):
    qid: str
    label: str
    valor: int


class WikidataSignal(BaseModel):
    qid: str | None
    url: str | None
    value: int | None
    matches: list[WikidataMatch]
    note: str | None = None


class AxisProposal(BaseModel):
    axis: str
    human_value: int | None
    proposed_value: int | None
    confidence: str
    differs: bool  # la proposta s'allunya ≥ review_gap del valor humà: revisa-ho
    text: TextSignal
    wikidata: WikidataSignal
    note: str | None = None


class OwnershipProposal(BaseModel):
    owners: list[str]
    source_url: str | None
    human_group: str | None
    human_verified: bool
    matches: bool | None  # None = Wikidata no en diu res


class OutletProposal(BaseModel):
    slug: str
    name: str
    human_status: str
    notice: str = NOTICE
    method: str = METHOD
    axes: list[AxisProposal]
    ownership: OwnershipProposal
    generated_at: datetime
    window_days: int


# --- configuració -----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class _Term:
    label: str
    alternatives: tuple[str, ...]
    side: int
    why: str


@dataclass(frozen=True)
class SignalsConfig:
    window_days: int
    min_hits: int
    confidence: dict[str, int]
    smoothing: float
    weights: dict[str, float]
    review_gap: int
    terms: dict[str, tuple[_Term, ...]]
    patterns: dict[str, re.Pattern[str]]
    wikidata: dict[str, dict[str, dict]]


def _compile(terms: tuple[_Term, ...]) -> re.Pattern[str]:
    groups = "|".join(f"(?P<g{i}>{'|'.join(re.escape(normalize(a).strip()) for a in t.alternatives)})" for i, t in enumerate(terms))
    return re.compile(rf"\b(?:{groups})\b")


@lru_cache(maxsize=4)
def load_signals(config_dir: Path) -> SignalsConfig:
    raw = yaml.safe_load((config_dir / "classification_signals.yaml").read_text(encoding="utf-8"))
    terms: dict[str, tuple[_Term, ...]] = {}
    for axis in AXES:
        items = raw["axes"][axis]["terms"]
        terms[axis] = tuple(_Term(str(t["t"][0]), tuple(str(a) for a in t["t"]), int(t["s"]), str(t["why"])) for t in items)
        if any(t.side not in (-1, 1) for t in terms[axis]):
            raise ValueError(f"classification_signals.yaml: el signe de cada terme de «{axis}» ha de ser -1 o 1")
    return SignalsConfig(
        window_days=int(raw.get("window_days", 90)), min_hits=int(raw.get("min_hits", 5)),
        confidence={k: int(v) for k, v in raw["confidence"].items()}, smoothing=float(raw.get("smoothing", 4)),
        weights={k: float(v) for k, v in raw["weights"].items()}, review_gap=int(raw.get("review_gap", 2)),
        terms=terms, patterns={a: _compile(terms[a]) for a in AXES},
        wikidata={a: dict(raw.get("wikidata", {}).get(a) or {}) for a in AXES},
    )


# --- Wikidata ---------------------------------------------------------------------------------------------------------

class WikidataConnector(HttpConnector):
    """Dues peticions per a TOTS els mitjans (entitats + etiquetes), memòria cau d'un dia i còpia caducada si Wikidata falla."""

    source = "wikidata"
    ttl_seconds = 24 * 3600

    def entities(self, qids: list[str]) -> dict:
        if not qids:
            return {"entities": {}, "labels": {}}
        data, *_ = self.get_json(WIKIDATA_API, {
            "action": "wbgetentities", "format": "json", "props": "claims", "ids": "|".join(sorted(qids)[:50]),
        })
        entities = {q: _claims(e) for q, e in (data.get("entities") or {}).items() if isinstance(e, dict)}
        values = sorted({v for e in entities.values() for vs in e.values() for v in vs})
        labels: dict[str, str] = {}
        for i in range(0, len(values), 50):
            lab, *_ = self.get_json(WIKIDATA_API, {
                "action": "wbgetentities", "format": "json", "props": "labels", "languages": "ca|es|en",
                "ids": "|".join(values[i:i + 50]),
            })
            for q, e in (lab.get("entities") or {}).items():
                names = e.get("labels") or {}
                label = next((names[lang]["value"] for lang in ("ca", "es", "en") if lang in names), None)
                if label:
                    labels[q] = label
        return {"entities": entities, "labels": labels}


def _claims(entity: dict) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for prop in ("P1387", "P1142", "P127", "P749"):
        ids = []
        for c in (entity.get("claims") or {}).get(prop, []):
            value = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
            if isinstance(value, dict) and re.fullmatch(r"Q\d+", str(value.get("id", ""))):
                ids.append(value["id"])
        out[prop] = ids
    return out


def wikidata_snapshot(settings: Settings, qids: list[str]) -> tuple[dict, str | None]:
    """(dades, avís). En demo, la instantània real versionada a `data/fixtures/wikidata/outlets.json`."""
    if settings.is_demo:
        import json

        data = json.loads((settings.fixtures_dir / "wikidata" / "outlets.json").read_text(encoding="utf-8"))
        return data, "Mode demo: instantània de Wikidata del " + data.get("fetched_at", "?")
    try:
        return WikidataConnector(settings).entities(qids), None
    except ConnectorError as exc:
        log.warning("Wikidata no disponible per a la proposta de mitjans: %s", exc)
        return {"entities": {}, "labels": {}}, "Wikidata no ha respost: proposta només amb el text."


# --- càlcul -----------------------------------------------------------------------------------------------------------

def _confidence(hits: int, cfg: SignalsConfig) -> str:
    if hits >= cfg.confidence["alta"]:
        return "alta"
    if hits >= cfg.confidence["mitjana"]:
        return "mitjana"
    return "baixa" if hits >= cfg.confidence["baixa"] else "sense prou dades"


def _clip(x: float) -> int:
    """Arrodoneix les meitats lluny del zero (simètric per als dos costats de l'eix; `round` de Python va al parell) i talla a ±3."""
    r = math.floor(abs(x) + 0.5)
    return max(-3, min(3, r if x >= 0 else -r))


def text_signal(rows: list[tuple[str, str, str, datetime]], axis: str, cfg: SignalsConfig) -> TextSignal:
    """`rows` = (títol, entradeta, url, data), dels més recents als més antics. Es compta cada terme un cop per article."""
    terms, pattern = cfg.terms[axis], cfg.patterns[axis]
    per_term = [0] * len(terms)
    examples: list[ExampleOut] = []
    for title, summary, url, published in rows:
        found = {int(k[1:]) for m in pattern.finditer(normalize(f"{title} {summary}")) for k, v in m.groupdict().items() if v}
        for i in found:
            per_term[i] += 1
        if found and len(examples) < 3:
            examples.append(ExampleOut(title=title, url=url, published_at=published, term=terms[min(found)].label))
    pos = sum(n for n, t in zip(per_term, terms, strict=True) if t.side > 0)
    neg = sum(n for n, t in zip(per_term, terms, strict=True) if t.side < 0)
    hits = pos + neg
    score = (pos - neg) / (hits + cfg.smoothing) if hits else 0.0
    evidence = sorted(
        (TermEvidence(term=t.label, side=t.side, articles=n, why=t.why) for n, t in zip(per_term, terms, strict=True) if n),
        key=lambda e: -e.articles,
    )
    return TextSignal(
        value=_clip(3 * score) if hits >= cfg.min_hits else None, score=round(score, 3), hits=hits, articles=len(rows),
        confidence=_confidence(hits, cfg), evidence=evidence[:8], examples=examples,
    )


def wikidata_signal(qid: str | None, snapshot: dict, axis: str, cfg: SignalsConfig, note: str | None) -> WikidataSignal:
    if not qid:
        return WikidataSignal(qid=None, url=None, value=None, matches=[], note="El mitjà no té element de Wikidata al catàleg.")
    entity = (snapshot.get("entities") or {}).get(qid) or {}
    mapping = cfg.wikidata[axis]
    labels = snapshot.get("labels") or {}
    matches = [
        WikidataMatch(qid=q, label=labels.get(q) or str(mapping[q].get("label", q)), valor=int(mapping[q]["valor"]))
        for q in dict.fromkeys(entity.get("P1387", []) + entity.get("P1142", [])) if q in mapping
    ]
    value = _clip(sum(m.valor for m in matches) / len(matches)) if matches else None
    return WikidataSignal(
        qid=qid, url=f"https://www.wikidata.org/wiki/{qid}", value=value, matches=matches,
        note=note or (None if matches else "Wikidata no hi té cap alineació ni ideologia aplicable a aquest eix."),
    )


def combine(human: int | None, text: TextSignal, wiki: WikidataSignal, cfg: SignalsConfig) -> AxisProposal:
    parts = [(v, cfg.weights[k]) for k, v in (("wikidata", wiki.value), ("text", text.value)) if v is not None]
    proposed = _clip(sum(v * w for v, w in parts) / sum(w for _, w in parts)) if parts else None
    note = None
    if wiki.value is not None and text.value is not None:
        if abs(wiki.value - text.value) <= 1:
            confidence = LEVELS[min(LEVELS.index(text.confidence) + 1, len(LEVELS) - 1)]
        else:
            confidence, note = "baixa", "Wikidata i el text no coincideixen: cal mirar-ho amb més cura."
    elif wiki.value is not None:
        confidence, note = "baixa", "Només Wikidata (font col·laborativa, sense prou titulars per contrastar-la)."
    else:
        confidence = text.confidence
    differs = proposed is not None and human is not None and abs(proposed - human) >= cfg.review_gap
    return AxisProposal(axis="", human_value=human, proposed_value=proposed, confidence=confidence, differs=differs,
                        text=text, wikidata=wiki, note=note)


def ownership(cfg_outlet: OutletConfig, snapshot: dict) -> OwnershipProposal:
    entity = (snapshot.get("entities") or {}).get(cfg_outlet.wikidata or "") or {}
    labels = snapshot.get("labels") or {}
    owners = [labels.get(q, q) for q in dict.fromkeys(entity.get("P127", []) + entity.get("P749", []))]
    group = cfg_outlet.propietat.grup
    matches = None
    if owners:
        g = normalize(group or "")
        matches = bool(g) and any(normalize(o) in g or (g and g in normalize(o)) for o in owners)
    return OwnershipProposal(
        owners=owners, source_url=f"https://www.wikidata.org/wiki/{cfg_outlet.wikidata}" if owners else None,
        human_group=group, human_verified=cfg_outlet.propietat.verificat, matches=matches,
    )


# --- punt d'entrada ---------------------------------------------------------------------------------------------------

_cache: dict[str, tuple[float, list[OutletProposal]]] = {}
_lock = threading.Lock()


def build_proposals(session: Session, settings: Settings | None = None, *, use_cache: bool = True) -> list[OutletProposal]:
    settings = settings or get_settings()
    key = f"{settings.database_url}|{settings.dada_mode}"
    with _lock:
        hit = _cache.get(key)
        if use_cache and hit and time.monotonic() - hit[0] < CACHE_S:
            return hit[1]
    cfg = load_signals(settings.config_dir)
    configs = [c for c in load_outlet_configs(settings.config_dir) if c.actiu]
    snapshot, note = wikidata_snapshot(settings, [c.wikidata for c in configs if c.wikidata])
    ids = {o.slug: o.id for o in session.exec(select(Outlet))}
    since = datetime.now(UTC) - timedelta(days=cfg.window_days)
    out: list[OutletProposal] = []
    for c in sorted(configs, key=lambda x: x.nom.lower()):
        rows: list[tuple[str, str, str, datetime]] = []
        if c.slug in ids:
            rows = [tuple(r) for r in session.exec(
                select(Article.title, Article.summary, Article.url, Article.published_at)
                .where(Article.outlet_id == ids[c.slug], col(Article.published_at) >= since)
                .order_by(col(Article.published_at).desc())
            ).all()]
        axes = []
        for axis in AXES:
            human = getattr(c.eixos, axis)
            proposal = combine(human.valor if human else None, text_signal(rows, axis, cfg),
                               wikidata_signal(c.wikidata, snapshot, axis, cfg, note), cfg)
            proposal.axis = axis
            axes.append(proposal)
        out.append(OutletProposal(
            slug=c.slug, name=c.nom, human_status=c.estat, axes=axes, ownership=ownership(c, snapshot),
            generated_at=datetime.now(UTC), window_days=cfg.window_days,
        ))
    with _lock:
        _cache[key] = (time.monotonic(), out)
    return out


AXIS_NAMES = {"esquerra_dreta": "esquerra–dreta", "nacional": "centralisme–sobiranisme"}


def _fmt(v: int | None) -> str:
    return "—" if v is None else f"{v:+d}"


def export_markdown(proposals: list[OutletProposal]) -> str:
    """Full de revisió per a una persona: valor humà, proposta, confiança, proves i propietat."""
    lines = [
        f"# Full de revisió de mitjans — {NOTICE}", "",
        f"Generat el {datetime.now(UTC):%Y-%m-%d %H:%M} UTC. {METHOD}", "",
        "Per a cada mitjà: confirma o corregeix el valor al seu `config/outlets/*.yaml` (amb `justificacio`, `fonts`, `revisat_el` i",
        "`revisor`). La proposta no canvia res per si sola.", "",
        "| Mitjà | Eix | Humà | Proposta | Confiança | Wikidata | Text (coincidències) | Revisa |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for p in proposals:
        for a in p.axes:
            wiki = ", ".join(f"{m.label} ({m.valor:+d})" for m in a.wikidata.matches) or "—"
            lines.append(
                f"| {_md(p.name)} | {AXIS_NAMES[a.axis]} | {_fmt(a.human_value)} | {_fmt(a.proposed_value)} | {a.confidence} | "
                f"{_md(wiki)} | {_fmt(a.text.value)} ({a.text.hits}) | {'**sí**' if a.differs else ''} |"
            )
    lines += ["", "## Propietat (Wikidata)", "", "| Mitjà | Al catàleg | Verificada | Wikidata diu | Coincideix |", "|---|---|---|---|---|"]
    for p in proposals:
        o = p.ownership
        match = "—" if o.matches is None else ("sí" if o.matches else "**no**")
        lines.append(f"| {_md(p.name)} | {_md(o.human_group or '—')} | {'sí' if o.human_verified else 'no'} | "
                     f"{_md(', '.join(o.owners) or '—')} | {match} |")
    lines += ["", "## Proves del text (termes més freqüents)", ""]
    for p in proposals:
        for a in p.axes:
            if a.text.evidence:
                terms = "; ".join(f"«{e.term}» ×{e.articles} ({e.side:+d})" for e in a.text.evidence[:5])
                lines.append(f"- **{_md(p.name)}**, {AXIS_NAMES[a.axis]}: {_md(terms)}")
    return "\n".join(lines) + "\n"


def _md(text: str) -> str:
    return re.sub(r"([\\`*_{}\[\]<>|])", r"\\\1", text)


CSV_FIELDS = ["slug", "name", "axis", "human_value", "proposed_value", "confidence", "differs", "wikidata_value", "wikidata_matches",
              "text_value", "text_hits", "text_articles", "owners_wikidata", "owner_catalog", "owner_matches"]


def export_csv(proposals: list[OutletProposal]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_FIELDS)
    w.writeheader()
    for p in proposals:
        for a in p.axes:
            w.writerow({
                "slug": p.slug, "name": _safe(p.name), "axis": a.axis, "human_value": a.human_value, "proposed_value": a.proposed_value,
                "confidence": a.confidence, "differs": a.differs, "wikidata_value": a.wikidata.value,
                "wikidata_matches": _safe("; ".join(m.label for m in a.wikidata.matches)), "text_value": a.text.value,
                "text_hits": a.text.hits, "text_articles": a.text.articles, "owners_wikidata": _safe("; ".join(p.ownership.owners)),
                "owner_catalog": _safe(p.ownership.human_group or ""), "owner_matches": p.ownership.matches,
            })
    return buf.getvalue()


def _safe(value: str) -> str:
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value

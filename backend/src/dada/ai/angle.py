"""Angle i posició als eixos de cada titular, per IA (Cercador, ADR 0018). Prompt versionat `angle-v1`.

El model veu un lot de titulars (amb entradeta) agrupats per tema, de diversos mitjans identificats amb CODIS NEUTRES (M1, M2…)
perquè no jutgi pel nom. Per a cada titular diu 1–2 angles, la posició als dos eixos i un fragment LITERAL que ho justifica.
La validació és estricta: angles de la llista, valors dins l'escala i cita literal del mateix titular (si no, no hi ha eixos).
"""

from __future__ import annotations

import re
from collections import Counter

from pydantic import BaseModel, Field, ValidationError

from dada.core.text import normalize
from dada.domain.models import Article, Outlet
from dada.modules.search.angles import ANGLES

PROMPT_VERSION = "angle-v2"
SYSTEM_PROMPT = f"""Ets un analista de mitjans. Reps titulars (amb entradeta) de mitjans diferents; el mitjà és un codi neutre (M1, M2…).
Per a CADA titular, identificat pel seu codi (A1, A2…), respon:
- angles: 1 o 2 angles des dels quals explica el fet, EXACTAMENT d'aquesta llista: {", ".join(ANGLES)}; si cap no hi encaixa
  (esports, cultura, temps, successos sense dimensió pública…), posa ["indeterminat"]
- esquerra_dreta: -3 (enfocament clarament d'esquerres) .. 0 (neutre) .. +3 (clarament de dretes)
- nacional: -3 (centralista/unionista) .. 0 .. +3 (sobiranista)
- evidence: fragment LITERAL i exacte del seu titular o entradeta (màx. 160 caràcters) que justifica la posició; buit si és 0 i 0.
Si el fet no té dimensió política o nacional, posa 0 (enters, mai buit). Compara amb com ho titulen els altres, però puntua cada titular per separat.
No endevinis pel mitjà: només pel text. Respon només amb JSON: {{"items": [{{"id", "angles", "esquerra_dreta", "nacional", "evidence"}}]}}."""

SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "id": {"type": "string"},
            "angles": {"type": "array", "items": {"type": "string", "enum": [*ANGLES, "indeterminat"]}, "minItems": 1, "maxItems": 2},
            "esquerra_dreta": {"type": "integer", "minimum": -3, "maximum": 3},
            "nacional": {"type": "integer", "minimum": -3, "maximum": 3},
            "evidence": {"type": "string", "maxLength": 160},
        },
        "required": ["id", "angles", "esquerra_dreta", "nacional", "evidence"],
    }}},
    "required": ["items"],
}


class _Item(BaseModel):
    id: str
    angles: list[str] = Field(min_length=1)
    esquerra_dreta: int = Field(ge=-3, le=3)
    nacional: int = Field(ge=-3, le=3)
    evidence: str = ""


class AngleOut(BaseModel):
    angles: list[str]
    esquerra_dreta: int | None
    nacional: int | None
    evidence: str = ""


_ALIASES = {
    "economia": "economic", "economica": "economic", "economico": "economic",
    "politica": "politic", "politico": "politic", "partidista": "politic",
    "legal": "judicial", "juridic": "judicial", "juridico": "judicial",
    "identitat": "identitari", "identitario": "identitari", "nacional": "identitari",
    "seguridad": "seguretat", "ordre public": "seguretat",
    "international": "internacional", "huma": "huma", "humana": "huma", "humano": "huma", "testimonial": "huma",
}


def canonical_angle(raw: str) -> str | None:
    """«Econòmic», «Polític / partidista», «humà»… → la clau de l'angle (els models sovint escriuen l'etiqueta o amb accents)."""
    for part in re.split(r"[/,]", normalize(str(raw))):
        key = " ".join(part.replace("_", " ").split())
        if key in ANGLES:
            return key
        if key in _ALIASES:
            return _ALIASES[key]
    return None


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def build_batch(articles: list[tuple[Article, Outlet]]) -> tuple[str, dict[str, dict]]:
    """Prompt d'usuari (`[A1 · M2] titular` + entradeta) i el mapa privat codi → titular. Cap nom ni domini de mitjà."""
    outlet_codes: dict[int, str] = {}
    lines, private = [], {}
    for n, (art, outlet) in enumerate(articles, start=1):
        m = outlet_codes.setdefault(outlet.id, f"M{len(outlet_codes) + 1}")
        code = f"A{n}"
        private[code] = {"article_id": art.id, "title": art.title, "summary": art.summary or ""}
        lines.append(f"[{code} · {m}] {art.title}\n{(art.summary or '')[:300]}".rstrip())
    return "\n\n".join(lines), private


def _axis_value(v: object) -> object:
    """Buit → 0; text o decimal numèric → enter; fora d'escala → ±3. El que no és un número es deixa tal qual (l'esquema el rebutja)."""
    if v is None or v == "":
        return 0
    try:
        n = round(float(v))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return v
    return max(-3, min(3, n))


def _coerce(item: dict) -> dict:
    """Petits defectes de format habituals dels models: id numèric, angle en text, eixos buits o en text, cita buida."""
    item = dict(item)
    if item.get("id") is not None and not isinstance(item["id"], str):
        item["id"] = str(item["id"])
    if isinstance(item.get("angles"), str):
        item["angles"] = [item["angles"]]
    if not item.get("angles"):
        item["angles"] = ["indeterminat"]
    for axis in ("esquerra_dreta", "nacional"):
        item[axis] = _axis_value(item.get(axis))
    item["evidence"] = item.get("evidence") or ""
    return item


def validate(raw: dict, private: dict[str, dict], reasons: Counter | None = None) -> dict[int, AngleOut]:
    """Només titulars del lot i angles de la llista; si la cita no és literal del mateix titular, l'angle es queda però sense eixos.
    `reasons` (opcional) compta per què es descarta o es retalla cada element (per al registre)."""
    reasons = reasons if reasons is not None else Counter()
    out: dict[int, AngleOut] = {}
    for item in (raw or {}).get("items") or []:
        if not isinstance(item, dict):
            reasons["esquema"] += 1
            continue
        try:
            it = _Item.model_validate(_coerce(item))
        except ValidationError as exc:
            field = ".".join(str(x) for x in exc.errors()[0]["loc"]) if exc.errors() else "?"
            reasons[f"esquema:{field}"] += 1
            continue
        info = private.get(it.id)
        if info is None:
            reasons["id_desconegut"] += 1
            continue
        angles = list(dict.fromkeys(a for a in (canonical_angle(x) for x in it.angles) if a))[:2]
        if not angles:  # fora de la llista (esports, cultura…): sense angle clar, però la posició als eixos continua valent
            reasons["angle_indeterminat"] += 1
            angles = ["indeterminat"]
        evidence = it.evidence.strip()[:160]
        source = _norm(f"{info['title']} {info['summary']}")
        neutral = it.esquerra_dreta == 0 and it.nacional == 0
        if (evidence and _norm(evidence) in source) or (neutral and not evidence):
            out[info["article_id"]] = AngleOut(angles=angles, esquerra_dreta=it.esquerra_dreta, nacional=it.nacional, evidence=evidence)
        else:
            reasons["cita_no_literal"] += 1
            out[info["article_id"]] = AngleOut(angles=angles, esquerra_dreta=None, nacional=None, evidence="")
    reasons["sense_resposta"] += sum(1 for code in private if code not in {str(i.get("id")) for i in (raw or {}).get("items") or []
                                                                         if isinstance(i, dict)})
    return out

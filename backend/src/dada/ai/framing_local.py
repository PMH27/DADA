"""Enfocament dels titulars per la IA local (ADR 0016): per a cada tema que cobreixen diversos mitjans, el model compara com el
titula cadascun i en diu la inclinació a cada eix, amb una cita literal del titular o l'entradeta. Sumat al llarg de centenars de
temes dona un senyal del mitjà. Només titulars i entradetes (regla d'or 5); res no surt de l'ordinador de la persona.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

PROMPT_VERSION = "framing-v1"
SYSTEM_PROMPT = """Ets un analista de mitjans. Reps diversos titulars (amb entradeta) de MITJANS DIFERENTS sobre el MATEIX fet.
Per a cada mitjà, compara com l'explica respecte als altres i puntua:
- esquerra_dreta: -3 (enfocament clarament d'esquerres) .. 0 (neutre) .. +3 (clarament de dretes)
- nacional: -3 (centralista/unionista) .. 0 .. +3 (sobiranista)
- evidence: fragment LITERAL i exacte del seu titular o entradeta (màx. 160 caràcters) que justifica la puntuació; buit si és 0 i 0.
Si el fet no té cap dimensió política o nacional, posa 0. No endevinis pel nom del mitjà: només pel text. Respon només amb JSON."""

SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "outlet": {"type": "string"},
            "esquerra_dreta": {"type": "integer", "minimum": -3, "maximum": 3},
            "nacional": {"type": "integer", "minimum": -3, "maximum": 3},
            "evidence": {"type": "string", "maxLength": 160},
        },
        "required": ["outlet", "esquerra_dreta", "nacional", "evidence"],
    }}},
    "required": ["items"],
}


class FramingItem(BaseModel):
    outlet: str
    esquerra_dreta: int = Field(ge=-3, le=3)
    nacional: int = Field(ge=-3, le=3)
    evidence: str = Field(default="", max_length=160)


def user_prompt(headlines: list[dict]) -> str:
    """headlines: [{outlet, title, summary}] — l'etiqueta del mitjà és un codi neutre perquè el model no jutgi pel nom."""
    return "\n\n".join(f"[{h['outlet']}] {h['title']}\n{h.get('summary') or ''}".strip() for h in headlines)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def validate(raw: dict, headlines: list[dict]) -> list[FramingItem]:
    """Només s'accepten mitjans del lot, valors dins l'escala i, si no és 0/0, una cita literal del seu propi text."""
    texts = {h["outlet"]: _norm(f"{h['title']} {h.get('summary') or ''}") for h in headlines}
    out: list[FramingItem] = []
    for item in (raw or {}).get("items") or []:
        try:
            it = FramingItem.model_validate(item)
        except ValidationError:
            continue
        if it.outlet not in texts:
            continue
        if (it.esquerra_dreta or it.nacional) and (len(_norm(it.evidence)) < 6 or _norm(it.evidence) not in texts[it.outlet]):
            continue  # puntuació sense cita literal: es descarta
        out.append(it)
    return out


Axis = Literal["esquerra_dreta", "nacional"]

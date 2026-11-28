"""Matís de context per a afirmacions (ADR 0017): el model LOCAL llegeix l'afirmació i el tros de conversa on surt.

Regles (anti-al·lucinació, regla d'or 2):
- El model només **classifica** (tipus, to) i proposa un **matís** amb una cita literal del context; mai no dona xifres.
- La cita s'ha de trobar literalment al context; si no, el matís es descarta.
- **Només rebaixa:** un «Verdader» del motor de regles pot passar a «Falta context» (veritat a mitges) amb confiança suficient.
  Cap altre veredicte no canvia, i el `Verdict` original es conserva.
"""

from __future__ import annotations

import hashlib
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

PROMPT_VERSION = "context-v1"
MIN_CONFIDENCE = 0.6
CLAIM_TYPES = ("xifra", "comparacio", "causal", "promesa", "exageracio", "opinio", "altre")
TONES = ("assertiu", "matisat", "ironic", "exagerat", "neutre")
NUANCES = ("cap", "falta_context", "veritat_a_mitges")
REASONS = ("cap", "dada_selectiva", "comparacio_enganyosa", "causalitat_no_provada", "periode_inadequat", "exageracio", "omissio")
REASON_LABELS = {
    "dada_selectiva": "dada triada a conveniència", "comparacio_enganyosa": "comparació enganyosa",
    "causalitat_no_provada": "atribueix una causa que la dada no prova", "periode_inadequat": "període triat a conveniència",
    "exageracio": "exageració", "omissio": "omet un context rellevant", "cap": "",
}

SYSTEM_PROMPT = """Ets un analista de verificació de dades en català. Reps una AFIRMACIÓ d'un debat o d'una notícia i el CONTEXT
(la conversa just abans i després). NO verifiques la xifra: un altre sistema ja l'ha comparat amb la font oficial.
La teva feina és dir:
- claim_type: xifra | comparacio | causal | promesa | exageracio | opinio | altre
- tone: assertiu | matisat | ironic | exagerat | neutre
- nuance: cap | falta_context | veritat_a_mitges  (si la manera d'usar la dada enganya encara que la xifra sigui certa)
- reason: cap | dada_selectiva | comparacio_enganyosa | causalitat_no_provada | periode_inadequat | exageracio | omissio
- evidence_quote: un fragment LITERAL i exacte del CONTEXT (màx. 200 caràcters) que justifica el matís; buit si nuance = cap
- confidence: 0..1
No inventis xifres ni fets. Si dubtes, nuance = cap. Respon només amb JSON."""

SCHEMA = {
    "type": "object",
    "properties": {
        "claim_type": {"type": "string", "enum": list(CLAIM_TYPES)},
        "tone": {"type": "string", "enum": list(TONES)},
        "nuance": {"type": "string", "enum": list(NUANCES)},
        "reason": {"type": "string", "enum": list(REASONS)},
        "evidence_quote": {"type": "string", "maxLength": 200},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    },
    "required": ["claim_type", "tone", "nuance", "reason", "evidence_quote", "confidence"],
}


class ContextAnalysis(BaseModel):
    claim_type: Literal["xifra", "comparacio", "causal", "promesa", "exageracio", "opinio", "altre"]
    tone: Literal["assertiu", "matisat", "ironic", "exagerat", "neutre"]
    nuance: Literal["cap", "falta_context", "veritat_a_mitges"]
    reason: Literal["cap", "dada_selectiva", "comparacio_enganyosa", "causalitat_no_provada", "periode_inadequat", "exageracio", "omissio"]
    evidence_quote: str = Field(default="", max_length=200)
    confidence: float = Field(ge=0, le=1)


def user_prompt(claim: str, context: str) -> str:
    return f"AFIRMACIÓ:\n{claim}\n\nCONTEXT:\n{context}"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def validate(raw: dict, context: str) -> tuple[ContextAnalysis | None, str | None]:
    """(anàlisi, motiu del rebuig). Una cita que no és al context anul·la el matís (però es conserven tipus i to)."""
    try:
        a = ContextAnalysis.model_validate(raw)
    except ValidationError as exc:
        return None, f"esquema invàlid ({exc.error_count()} errors)"
    if a.nuance != "cap":
        quote = _norm(a.evidence_quote)
        if len(quote) < 8 or quote not in _norm(context):
            return a.model_copy(update={"nuance": "cap", "reason": "cap", "evidence_quote": ""}), "cita no literal: matís descartat"
    return a, None


def apply_policy(engine_label: str | None, a: ContextAnalysis | None) -> tuple[str | None, bool]:
    """(etiqueta efectiva, s'ha aplicat el matís). Només rebaixa «Verdader» → «Falta context»."""
    if a is None or engine_label != "Verdader" or a.nuance == "cap" or a.confidence < MIN_CONFIDENCE:
        return engine_label, False
    return "Falta context", True


def explain(a: ContextAnalysis) -> str:
    kind = "veritat a mitges" if a.nuance == "veritat_a_mitges" else "falta context"
    reason = REASON_LABELS.get(a.reason, "")
    return f"Matís assistit per IA: {kind}" + (f" ({reason})" if reason else "") + f". «{a.evidence_quote}»"


def redacted(text: str) -> str:
    """Per al registre d'IA: cap text de tercers, només longitud i empremta."""
    return f"[redactat: text de tercers no desat · {len(text)} caràcters · sha256:{hashlib.sha256(text.encode()).hexdigest()[:16]}]"

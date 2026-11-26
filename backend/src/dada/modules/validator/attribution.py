"""Atribució heurística d'una frase a un actor públic de l'Hemeroteca («Marta Vidal ha afirmat que…», «segons Joan Serra»).

Només coincidència de nom complet normalitzat (sense accents ni majúscules) i verb/marca de citació a la mateixa frase.
És una heurística: el resultat sempre es mostra com a «atribuïda al text» i la persona pot indicar l'orador a mà.
"""

import re
from dataclasses import dataclass

from dada.core.text import normalize

_SPEECH = (
    "ha dit", "va dir", "diu", "ha afirmat", "va afirmar", "afirma", "assegura", "ha assegurat", "va assegurar", "declara",
    "ha declarat", "sosté", "ha sostingut", "ha explicat", "explica", "ha anunciat", "anuncia", "ha reiterat", "ha defensat",
    "defensa", "ha criticat", "denuncia", "ha denunciat", "ha assenyalat", "assenyala", "segons", "ha manifestat", "ha insistit",
    "ha dicho", "dijo", "ha afirmado", "afirmó", "asegura", "ha asegurado", "declaró", "sostiene", "ha explicado", "según",
    "ha defendido", "ha criticado", "ha denunciado", "ha señalado", "ha insistido", "ha anunciado",
)
_SPEECH_RE = re.compile(r"\b(?:" + "|".join(re.escape(normalize(v)) for v in _SPEECH) + r")\b")
_PAREN_RE = re.compile(r"\s*\([^)]*\)")


@dataclass(frozen=True)
class ActorRef:
    id: int
    slug: str
    name: str


def _core_name(name: str) -> str:
    """«Marta Vidal (demo)» -> «marta vidal» (normalitzat)."""
    return " ".join(normalize(_PAREN_RE.sub("", name)).split())


def attribute_actor(sentence: str, actors: list[ActorRef]) -> ActorRef | None:
    """L'actor que apareix amb nom complet a la frase junt amb un verb de citació; None si no n'hi ha cap (o si n'hi ha més d'un)."""
    norm = " ".join(normalize(sentence).split())
    if not _SPEECH_RE.search(norm) and not any(q in sentence for q in ("«", "“", '"')):
        return None
    found = [a for a in actors if (core := _core_name(a.name)) and re.search(rf"\b{re.escape(core)}\b", norm)]
    return found[0] if len(found) == 1 else None


_SPEECH_QUE_RE = re.compile(r"(?:" + "|".join(re.escape(v) for v in _SPEECH) + r")\s+(?:que|de que)\s+(.+)$", re.IGNORECASE)


def strip_attribution(sentence: str, name: str) -> str:
    """El que diu l'actor, sense «Nom Cognom ha afirmat que…»: així el creuament compara contingut i no la fórmula de citació."""
    s = re.sub(re.escape(_PAREN_RE.sub("", name).strip()), "", sentence, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip(" ,:;—-")
    m = _SPEECH_QUE_RE.search(s)
    core = (m.group(1) if m else s).strip(" ,:;—-\"«»“”")
    return (core[:1].upper() + core[1:]) if len(core) >= 20 else sentence

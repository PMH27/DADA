"""Detecció d'afirmacions verificables: factuals (dades, xifres, lleis, fets) vs opinions (judicis de valor)."""

from dada.ai.base import AIProvider
from dada.ai.schemas import ClaimClassification

MAX_CLAIMS_PER_SEGMENT = 40


def find_claims(provider: AIProvider, segment_text: str) -> list[ClaimClassification]:
    """Classifica les frases del segment. El proveïdor decideix factual/opinió; aquí només s'acota i es dedupliquen."""
    seen: set[str] = set()
    out: list[ClaimClassification] = []
    for c in provider.classify_claims(segment_text):
        key = " ".join(c.text.split()).lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
        if len(out) >= MAX_CLAIMS_PER_SEGMENT:
            break
    return out

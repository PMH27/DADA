"""Extracció estructurada de camps d'una afirmació (mètrica, territori, període, valor, unitat) i de normes.

Els camps numèrics/de text els omple el proveïdor d'IA (regles o LLM, validat contra el text); les referències
a normes i dates complertes les extreu sempre un regex determinista.
"""

import re
from dataclasses import dataclass
from datetime import date

from dada.ai.base import AIProvider
from dada.ai.schemas import Slots
from dada.core.text import normalize

_RANKS = (
    r"Llei\s+org[aà]nica|Ley\s+Org[aá]nica|Reial\s+decret[\s-]+llei|Real\s+Decreto[\s-]+ley|"
    r"Reial\s+decret\s+legislatiu|Real\s+Decreto\s+Legislativo|Decret[\s-]+llei|Decret\s+legislatiu|"
    r"Reial\s+decret|Real\s+Decreto|Llei|Ley|Decret|Decreto"
)
_NORM_RE = re.compile(rf"\b(?P<rank>{_RANKS})\s+(?:n\.?[ºo°]?\s*)?(?P<num>\d{{1,4}}/\d{{4}})\b", re.IGNORECASE)

_MONTHS = {
    "gener": 1, "enero": 1, "febrer": 2, "febrero": 2, "marc": 3, "marzo": 3, "abril": 4, "maig": 5, "mayo": 5,
    "juny": 6, "junio": 6, "juliol": 7, "julio": 7, "agost": 8, "agosto": 8, "setembre": 9, "septiembre": 9,
    "octubre": 10, "novembre": 11, "noviembre": 11, "desembre": 12, "diciembre": 12,
}
_DATE_RE = re.compile(
    r"\b(\d{1,2})\s+(?:de\s+|d')\s*(\w+)(?:\s+(?:de\s+|del\s+)?(\d{4}))?\b", re.IGNORECASE
)
_REPEALED = re.compile(r"\b(derogad[ao]|derogada)\b", re.IGNORECASE)
_IN_FORCE = re.compile(r"\b(vigent|vigente|en vigor)\b", re.IGNORECASE)


@dataclass(frozen=True)
class NormRef:
    rank: str
    number: str  # "12/2023"
    claimed_date: date | None = None
    claimed_status: str | None = None  # "in_force" | "repealed"

    @property
    def label(self) -> str:
        return f"{self.rank} {self.number}"


def extract_dates(text: str, default_year: int | None = None) -> list[date]:
    """Dates «24 de maig de 2023»; si falta l'any s'usa `default_year` (p. ex. el de «Llei 12/2023, de 24 de maig»)."""
    out = []
    for m in _DATE_RE.finditer(text):
        month = _MONTHS.get(normalize(m.group(2)))
        year = int(m.group(3)) if m.group(3) else default_year
        if month and year:
            try:
                out.append(date(year, month, int(m.group(1))))
            except ValueError:
                continue
    return out


def extract_norm_refs(text: str) -> list[NormRef]:
    refs: list[NormRef] = []
    status = "repealed" if _REPEALED.search(text) else "in_force" if _IN_FORCE.search(text) else None
    for m in _NORM_RE.finditer(text):
        rank = " ".join(m.group("rank").split())
        dates = extract_dates(text, default_year=int(m.group("num").split("/")[1]))
        ref = NormRef(rank=rank, number=m.group("num"), claimed_date=dates[0] if dates else None, claimed_status=status)
        if all((r.rank.lower(), r.number) != (ref.rank.lower(), ref.number) for r in refs):
            refs.append(ref)
    return refs


def extract_slots(provider: AIProvider, claim_text: str) -> Slots:
    return provider.extract_slots(claim_text)

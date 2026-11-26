"""Esquemes d'entrada/sortida de la capa d'IA. Qualsevol proveïdor (regles o LLM) retorna aquests tipus."""

from typing import Literal

from pydantic import BaseModel, Field

ClaimKind = Literal["factual", "opinion", "unknown"]


class ClaimClassification(BaseModel):
    """Una frase del text classificada com a afirmació factual, opinió o indeterminada."""

    text: str  # sempre una frase literal del text d'entrada
    kind: ClaimKind = "unknown"
    check_worthy: bool = False  # val la pena verificar-la contra fonts oficials
    confidence: float = Field(0.0, ge=0, le=1)
    reasons: list[str] = []
    engine: str = "rules"  # rules | llm | rules_fallback


class Slots(BaseModel):
    """Camps estructurats d'una afirmació. La IA només omple el que apareix literalment al text."""

    metric: str | None = None  # clau canònica: atur, ipc, pib, deute_public, poblacio...
    territory: str | None = None
    period: str | None = None
    value: float | None = None
    unit: str | None = None  # %, euros, milions...
    comparator: str | None = None  # more_than | less_than | about | up | down
    engine: str = "rules"


class FramingResult(BaseModel):
    """Termòmetre de framing: puntuació 0-100 amb desglossament visible (transparència)."""

    score: float = Field(0.0, ge=0, le=100)
    label: str = "informatiu"
    # components normalitzats 0..1 (abans de ponderar)
    clickbait: float = 0.0
    evaluative: float = 0.0
    emotional: float = 0.0
    evaluative_ratio: float = 0.0  # adjectius valoratius / paraules
    matched_clickbait: list[str] = []
    matched_evaluative: list[str] = []
    matched_emotional: list[str] = []
    quoted_actors: list[str] = []  # a qui es dona veu
    quote_count: int = 0
    engine: str = "rules"


class StanceResult(BaseModel):
    """Relació entre dues declaracions sobre el mateix tema. Sempre heurística; revisió humana."""

    relation: Literal["contradictory", "consistent", "unrelated"] = "unrelated"
    topic_overlap: float = 0.0
    polarity_a: int = 0
    polarity_b: int = 0
    confidence: float = Field(0.0, ge=0, le=1)
    needs_review: bool = True
    engine: str = "rules"

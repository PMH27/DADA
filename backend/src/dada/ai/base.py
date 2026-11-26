"""Interfície de proveïdors d'IA. El nucli (pipeline) només coneix `AIProvider`."""

from abc import ABC, abstractmethod

from dada.ai.schemas import ClaimClassification, FramingResult, Slots, StanceResult


class AIProvider(ABC):
    name: str = "base"
    model: str | None = None
    prompt_version: str | None = None
    #: True si les sortides poden venir d'un model generatiu (ha d'etiquetar-se «assistit per IA»)
    generative: bool = False

    @abstractmethod
    def classify_claims(self, text: str) -> list[ClaimClassification]:
        """Separa les frases d'un text en afirmacions factuals verificables i opinions."""

    @abstractmethod
    def extract_slots(self, claim: str) -> Slots:
        """Extreu camps estructurats (mètrica, territori, període, valor, unitat) d'una afirmació."""

    @abstractmethod
    def score_framing(self, title: str, summary: str = "") -> FramingResult:
        """Puntuació de framing d'un titular (clickbait, valoratius, emocional, actors citats)."""

    @abstractmethod
    def stance(self, a: str, b: str) -> StanceResult:
        """Relació entre dues declaracions (per a la hemeroteca)."""

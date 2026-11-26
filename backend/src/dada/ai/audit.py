"""Registre auditable (AI Act): cada sortida d'IA queda a `ai_decision_log` amb proveïdor, model i versió."""

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel
from sqlmodel import Session

from dada.ai.base import AIProvider
from dada.ai.schemas import ClaimClassification, FramingResult, Slots, StanceResult
from dada.domain.models import AIDecisionLog


def _dump(obj: Any) -> Any:
    if isinstance(obj, BaseModel):
        return obj.model_dump()
    if isinstance(obj, list):
        return [_dump(o) for o in obj]
    return obj


class AuditedProvider(AIProvider):
    """Embolcall que desa cada crida a la BD. No fa commit: el crida decideix (lots)."""

    def __init__(self, inner: AIProvider, session: Session):
        self._inner = inner
        self._session = session
        self.name = inner.name
        self.model = inner.model
        self.prompt_version = inner.prompt_version
        self.generative = inner.generative

    def _log(self, task: str, input_text: str, result: Any, engines: set[str]) -> None:
        # «Assistit per IA» només si hi ha intervingut un model generatiu en aquesta sortida
        ai = self._inner.generative and "llm" in engines
        self._session.add(
            AIDecisionLog(
                provider=self._inner.name, model=self._inner.model, task=task,
                prompt_version=self._inner.prompt_version, input_text=input_text[:4000],
                output={"result": _dump(result), "engines": sorted(engines)}, ai_assisted=ai,
            )
        )

    def _run(self, task: str, input_text: str, fn: Callable[[], Any], engines_of: Callable[[Any], set[str]]):
        result = fn()
        self._log(task, input_text, result, engines_of(result))
        return result

    def classify_claims(self, text: str) -> list[ClaimClassification]:
        return self._run("classify_claims", text, lambda: self._inner.classify_claims(text),
                         lambda r: {c.engine for c in r} or {"rules"})

    def extract_slots(self, claim: str) -> Slots:
        return self._run("extract_slots", claim, lambda: self._inner.extract_slots(claim), lambda r: {r.engine})

    def score_framing(self, title: str, summary: str = "") -> FramingResult:
        return self._run("score_framing", title, lambda: self._inner.score_framing(title, summary),
                         lambda r: {r.engine})

    def stance(self, a: str, b: str) -> StanceResult:
        return self._run("stance", f"A: {a}\nB: {b}", lambda: self._inner.stance(a, b), lambda r: {r.engine})

"""Proveïdors basats en LLM (Ollama local, API compatible amb OpenAI, Anthropic).

Principis:
- El LLM només *classifica* i *extreu camps*; mai genera xifres oficials ni veredictes.
- Tota sortida es valida: les afirmacions han de ser frases literals del text i els valors numèrics
  han d'aparèixer al text. El que no es pot validar es descarta (anti-al·lucinació).
- Si el servei falla o respon text no vàlid, es retorna la sortida del RulesProvider (engine=rules_fallback).
- El framing és sempre determinista (regles): és una mesura comparable entre mitjans, no una opinió del model.
"""

import json
import logging
import re
from abc import abstractmethod

import httpx

from dada.ai import prompts
from dada.ai.base import AIProvider
from dada.ai.rules import lexicons as lx
from dada.ai.rules.provider import _NUM_RE, _YEAR_RE, RulesProvider, _parse_number
from dada.ai.schemas import ClaimClassification, FramingResult, Slots, StanceResult
from dada.core.config import Settings
from dada.core.text import normalize

log = logging.getLogger(__name__)

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)
_KINDS = {"factual", "opinion", "unknown"}
_COMPARATORS = {"more_than", "less_than", "about", "up", "down"}
_UNITS = {"%", "euros", "milions", "milers"}


def extract_json(raw: str) -> dict:
    """Obté l'objecte JSON d'una resposta (tolera blocs ```json i text al voltant)."""
    raw = raw.strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        m = _JSON_RE.search(raw)
        if not m:
            raise ValueError("resposta sense JSON") from None
        data = json.loads(m.group(0))
    if not isinstance(data, dict):
        raise ValueError("el JSON no és un objecte")
    return data


def _squash(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _numbers_in(text: str) -> set[float]:
    return {v for m in _NUM_RE.finditer(text) if (v := _parse_number(m.group(1))) is not None}


class LLMProvider(AIProvider):
    generative = True
    prompt_version = prompts.PROMPT_VERSION

    def __init__(self, settings: Settings, fallback: RulesProvider | None = None):
        self._settings = settings
        self._fallback = fallback or RulesProvider()
        self._timeout = max(settings.http_timeout_s, 30.0)  # els LLM són més lents que un RSS

    @abstractmethod
    def _complete(self, system: str, user: str) -> str:
        """Una crida al model; retorna el text de la resposta."""

    def _ask(self, system: str, user: str) -> dict | None:
        try:
            return extract_json(self._complete(system, user))
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            log.warning("%s: crida LLM fallida (%s: %s); s'usa el RulesProvider", self.name, type(exc).__name__, exc)
            return None

    # --- afirmacions
    def classify_claims(self, text: str) -> list[ClaimClassification]:
        data = self._ask(prompts.CLAIMS_SYSTEM, prompts.claims_user(text))
        if data is None or not isinstance(data.get("claims"), list):
            return [c.model_copy(update={"engine": "rules_fallback"}) for c in self._fallback.classify_claims(text)]
        haystack = _squash(text)
        out: list[ClaimClassification] = []
        for item in data["claims"]:
            if not isinstance(item, dict) or not isinstance(item.get("text"), str):
                continue
            sentence = item["text"].strip()
            if not sentence or _squash(sentence) not in haystack:
                log.info("Afirmació descartada (no literal al text): %.60s", sentence)
                continue
            kind = item.get("kind") if item.get("kind") in _KINDS else "unknown"
            try:
                conf = min(1.0, max(0.0, float(item.get("confidence", 0.5))))
            except (TypeError, ValueError):
                conf = 0.5
            out.append(
                ClaimClassification(
                    text=sentence, kind=kind, confidence=round(conf, 2), engine="llm",
                    check_worthy=bool(item.get("check_worthy")) and kind == "factual",
                    reasons=["classificat per LLM"],
                )
            )
        return out

    # --- camps
    def extract_slots(self, claim: str) -> Slots:
        data = self._ask(prompts.SLOTS_SYSTEM, prompts.slots_user(claim))
        if data is None:
            return self._fallback.extract_slots(claim).model_copy(update={"engine": "rules_fallback"})
        norm = normalize(claim)
        slots = Slots(engine="llm")
        metric = data.get("metric")
        if metric in lx.METRIC_KEYWORDS:
            slots.metric = metric
        terr = data.get("territory")
        if isinstance(terr, str) and normalize(terr) in norm:
            slots.territory = terr
        period = data.get("period")
        if isinstance(period, str):
            years = _YEAR_RE.findall(period)
            if all(y in claim for y in years):  # qualsevol any citat ha d'aparèixer al text
                slots.period = period
        value = data.get("value")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if any(abs(value - n) < 1e-9 for n in _numbers_in(claim)):  # el valor ha de ser al text
                slots.value = float(value)
                unit = data.get("unit")
                slots.unit = unit if unit in _UNITS else None
            else:
                log.info("Valor descartat (no apareix al text): %s", value)
        comp = data.get("comparator")
        slots.comparator = comp if comp in _COMPARATORS else None
        return slots

    # --- framing (determinista)
    def score_framing(self, title: str, summary: str = "") -> FramingResult:
        return self._fallback.score_framing(title, summary)

    # --- stance
    def stance(self, a: str, b: str) -> StanceResult:
        data = self._ask(prompts.STANCE_SYSTEM, prompts.stance_user(a, b))
        if data is None or data.get("relation") not in {"contradictory", "consistent", "unrelated"}:
            return self._fallback.stance(a, b).model_copy(update={"engine": "rules_fallback"})
        try:
            conf = min(1.0, max(0.0, float(data.get("confidence", 0.5))))
        except (TypeError, ValueError):
            conf = 0.5
        return StanceResult(relation=data["relation"], confidence=round(conf, 2), needs_review=True, engine="llm")


class OllamaProvider(LLMProvider):
    """Models locals via Ollama (p. ex. Salamandra-2B, Qwen3.5-4B quantitzats; ~4 GB de VRAM)."""

    name = "ollama"

    def __init__(self, settings: Settings, fallback: RulesProvider | None = None):
        super().__init__(settings, fallback)
        self._base = (settings.llm_base_url or "http://localhost:11434").rstrip("/")
        self.model = settings.llm_model or "qwen3.5:4b"

    def _complete(self, system: str, user: str) -> str:
        r = httpx.post(
            f"{self._base}/api/chat", timeout=self._timeout,
            json={
                "model": self.model, "stream": False, "format": "json",
                "options": {"temperature": 0},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
        )
        r.raise_for_status()
        return r.json()["message"]["content"]


class OpenAICompatibleProvider(LLMProvider):
    """Qualsevol API compatible amb `/chat/completions` (Groq, Together AI, Scaleway, vLLM...)."""

    name = "openai_compatible"

    def __init__(self, settings: Settings, fallback: RulesProvider | None = None):
        super().__init__(settings, fallback)
        if not settings.llm_base_url or not settings.llm_model:
            raise ValueError("openai_compatible requereix LLM_BASE_URL i LLM_MODEL (i normalment LLM_API_KEY)")
        self._base = settings.llm_base_url.rstrip("/")
        self.model = settings.llm_model

    def _complete(self, system: str, user: str) -> str:
        headers = {"Content-Type": "application/json"}
        if self._settings.llm_api_key:
            headers["Authorization"] = f"Bearer {self._settings.llm_api_key}"
        r = httpx.post(
            f"{self._base}/chat/completions", headers=headers, timeout=self._timeout,
            json={
                "model": self.model, "temperature": 0, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
        )
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


class AnthropicProvider(LLMProvider):
    """API de Claude (Messages API directa amb httpx; sense SDK addicional)."""

    name = "anthropic"
    API_URL = "https://api.anthropic.com/v1/messages"

    def __init__(self, settings: Settings, fallback: RulesProvider | None = None):
        super().__init__(settings, fallback)
        if not settings.llm_api_key:
            raise ValueError("anthropic requereix LLM_API_KEY")
        self.model = settings.llm_model or "claude-haiku-5-5"

    def _complete(self, system: str, user: str) -> str:
        r = httpx.post(
            self.API_URL, timeout=self._timeout,
            headers={
                "x-api-key": self._settings.llm_api_key or "", "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": self.model, "max_tokens": 1024, "temperature": 0, "system": system,
                "messages": [{"role": "user", "content": user}],
            },
        )
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"] if b.get("type") == "text")

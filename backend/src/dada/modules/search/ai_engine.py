"""Client mínim d'una API compatible amb OpenAI (Groq, pla gratuït) per a la IA del Cercador. Configuració pròpia
(`ANGLE_AI_*`), separada d'`AI_PROVIDER`: no canvia el comportament del validador ni del verificador."""

from __future__ import annotations

import httpx

from dada.ai.llm import extract_json
from dada.core.config import Settings


class EngineError(RuntimeError):
    pass


class EngineBusy(EngineError):
    """429 o similar: cal esperar (`retry_after` segons, si el servei ho diu)."""

    def __init__(self, retry_after: float | None = None):
        super().__init__(f"servei ocupat (retry_after={retry_after})")
        self.retry_after = retry_after


class InvalidAnswer(EngineError):
    """La petició s'ha fet, però la resposta no és el JSON esperat."""


class GroqEngine:
    name = "groq"

    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self.base = (settings.angle_ai_base_url or "").rstrip("/")
        self.key = settings.angle_ai_api_key.get_secret_value() if settings.angle_ai_api_key else None
        self.model = settings.angle_ai_model
        self.reasoning_effort = settings.angle_ai_reasoning_effort
        self._client = client

    @property
    def available(self) -> bool:
        return bool(self.base and self.key and self.model)

    def complete_json(self, system: str, user: str) -> dict:
        if not self.available:
            raise EngineError("motor sense configurar")
        body = {"model": self.model, "temperature": 0, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if self.reasoning_effort:  # models que «pensen» abans de respondre: menys esforç = molts menys tokens del límit gratuït
            body["reasoning_effort"] = self.reasoning_effort
        headers = {"Authorization": f"Bearer {self.key}", "User-Agent": "DADA-cercador/0.1"}
        client = self._client or httpx.Client(timeout=60)
        try:
            resp = client.post(f"{self.base}/chat/completions", json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise EngineError(f"{type(exc).__name__}") from exc
        finally:
            if self._client is None:
                client.close()
        if resp.status_code == 429:
            ra = resp.headers.get("retry-after")
            try:
                raise EngineBusy(float(ra) if ra else None)
            except ValueError:
                raise EngineBusy(None) from None
        if resp.status_code >= 400:
            raise EngineError(f"HTTP {resp.status_code}")
        try:
            return extract_json(resp.json()["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise InvalidAnswer(f"resposta invàlida: {exc}") from exc

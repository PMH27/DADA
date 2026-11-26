"""Selecció del proveïdor d'IA segons `AI_PROVIDER`. Si la configuració és incompleta, cau a `rules`."""

import logging
from dataclasses import dataclass

from dada.ai.base import AIProvider
from dada.ai.llm import AnthropicProvider, OllamaProvider, OpenAICompatibleProvider
from dada.ai.rules.provider import RulesProvider
from dada.core.config import Settings, get_settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProviderSelection:
    provider: AIProvider
    requested: str
    warning: str | None = None

    @property
    def effective(self) -> str:
        return self.provider.name


def select_provider(settings: Settings | None = None) -> ProviderSelection:
    s = settings or get_settings()
    builders = {
        "rules": lambda: RulesProvider(),
        "ollama": lambda: OllamaProvider(s),
        "openai_compatible": lambda: OpenAICompatibleProvider(s),
        "anthropic": lambda: AnthropicProvider(s),
    }
    try:
        return ProviderSelection(builders[s.ai_provider](), s.ai_provider)
    except ValueError as exc:
        msg = f"AI_PROVIDER={s.ai_provider} no és utilitzable ({exc}); s'usa 'rules'."
        log.warning(msg)
        return ProviderSelection(RulesProvider(), s.ai_provider, warning=msg)


def get_provider(settings: Settings | None = None) -> AIProvider:
    return select_provider(settings).provider

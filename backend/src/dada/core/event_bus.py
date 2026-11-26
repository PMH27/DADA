"""Bus d'esdeveniments intern, minimal. La Fase 3 hi penjarà el streaming d'àudio."""

import asyncio
import inspect
import logging
from collections import defaultdict
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

Handler = Callable[[str, Any], Any]


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = defaultdict(list)
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Bucle de l'aplicació; permet publicar des de fils de treball cap a handlers async."""
        self._loop = loop

    def subscribe(self, topic: str, handler: Handler) -> None:
        if handler not in self._handlers[topic]:  # idempotent: cada app/test pot registrar-lo
            self._handlers[topic].append(handler)

    def publish(self, topic: str, payload: Any = None) -> None:
        for handler in list(self._handlers.get(topic, ())):
            try:
                result = handler(topic, payload)
                if inspect.isawaitable(result):
                    self._schedule(result)
            except Exception:  # un subscriptor no ha de trencar el publicador
                log.exception("Handler de '%s' ha fallat", topic)

    def _schedule(self, awaitable: Any) -> None:
        if self._loop is not None and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(awaitable, self._loop)
        else:
            asyncio.ensure_future(awaitable)


event_bus = EventBus()

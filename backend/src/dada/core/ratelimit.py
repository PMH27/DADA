"""Límits de ritme i de concurrència en memòria (només es fan servir en desplegament remot, ADR 0011).

Un sol procés (APScheduler i SQLite ja obliguen a un sol worker), així que no cal cap servei extern. L'estat es perd en reiniciar:
és el que es vol (no es desa cap IP al disc).
"""

import threading
import time
from collections import deque
from collections.abc import Callable
from contextlib import contextmanager

from fastapi import HTTPException, Request

from dada.core.config import get_settings

MAX_KEYS = 10_000


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, window: float) -> deque[float]:
        dq = self._hits.setdefault(key, deque())
        cutoff = self._clock() - window
        while dq and dq[0] <= cutoff:
            dq.popleft()
        return dq

    def _make_room(self, key: str) -> None:
        if len(self._hits) >= MAX_KEYS and key not in self._hits:
            self._hits.pop(next(iter(self._hits)))  # el més antic: no creix sense límit sota un atac amb moltes IP

    def count(self, key: str, window: float = 60.0) -> int:
        with self._lock:
            dq = self._prune(key, window)
            n = len(dq)
            if not dq:
                self._hits.pop(key, None)
            return n

    def record(self, key: str) -> None:
        with self._lock:
            self._make_room(key)
            self._hits.setdefault(key, deque()).append(self._clock())

    def allow(self, key: str, limit: int, window: float = 60.0) -> bool:
        """Registra el cop i diu si encara és dins el límit."""
        if limit <= 0:
            return True
        with self._lock:
            self._make_room(key)
            dq = self._prune(key, window)
            if len(dq) >= limit:
                return False
            dq.append(self._clock())
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    """IP del client. Darrere del proxy de Railway, uvicorn (`--proxy-headers`) ja l'ha posada a `request.client`."""
    return request.client.host if request.client else "desconegut"


GLOBAL_FACTOR = 6  # topall total (totes les IP) = límit per IP × 6


def rate_limited(bucket: str, setting: str):
    """Dependència de FastAPI: màxim `settings.<setting>` cops per minut i IP, i `× GLOBAL_FACTOR` en total. Només actua en remot.

    El topall global és la segona línia de defensa: si el proxy deixa passar un `X-Forwarded-For` falsificat, rotar d'IP no dona
    peticions il·limitades (ni descàrregues d'URL il·limitades)."""

    def dep(request: Request) -> None:
        s = get_settings()
        if not s.is_remote:
            return
        per_ip = int(getattr(s, setting))
        if not limiter.allow(f"{bucket}:{client_ip(request)}", per_ip):
            raise HTTPException(
                429, "Massa peticions des d'aquesta adreça. Espera un minut i torna-ho a provar.", headers={"Retry-After": "60"}
            )
        if not limiter.allow(f"{bucket}:*", per_ip * GLOBAL_FACTOR):
            raise HTTPException(
                429, "El servidor té massa peticions ara mateix. Torna-ho a provar d'aquí a un minut.", headers={"Retry-After": "60"}
            )

    return dep


class ConcurrencyGate:
    """Limita quantes descàrregues d'URL hi ha alhora (cada una pot esperar fins a 15 s de cortesia en remot)."""

    def __init__(self) -> None:
        self._active = 0
        self._lock = threading.Lock()

    @contextmanager
    def slot(self, limit: int):
        with self._lock:
            if self._active >= max(1, limit):
                raise HTTPException(
                    503, "El servidor ja està descarregant altres pàgines. Torna-ho a provar d'aquí a uns segons.",
                    headers={"Retry-After": "15"},
                )
            self._active += 1
        try:
            yield
        finally:
            with self._lock:
                self._active -= 1


fetch_gate = ConcurrencyGate()

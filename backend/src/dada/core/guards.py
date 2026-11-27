"""Guardes d'accés de l'API (ADR 0009, 0010 i 0011).

- `require_client(valor)`: els POST que escriuen o fan xarxa exigeixen la capçalera `X-DADA-Client: <valor>` (no és una capçalera
  «simple»: un altre web necessita un preflight CORS que no concedim). En **local** a més cal `Host` local (DNS rebinding) i, si hi ha
  `Origin`, que sigui de `CORS_ORIGINS`. En **remot** l'`Origin` és obligatori i ha de ser de `CORS_ORIGINS`; el `Host` ja el valida
  `TrustedHostMiddleware`. L'`Origin` el posa el navegador: **no és autenticació** (un `curl` el pot falsificar); per això el que fa
  mal (purga, ingesta, revisions, registre d'IA, captura, descàrrega d'URL) exigeix a més `require_admin`.
- `require_admin`: `Authorization: Bearer <ADMIN_TOKEN>`. En local sense `ADMIN_TOKEN` no s'exigeix (una sola persona al seu ordinador).
"""

import hashlib
import hmac

from fastapi import HTTPException, Request

from dada.core.config import get_settings
from dada.core.ratelimit import client_ip, limiter

CLIENT_HEADER = "x-dada-client"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
ADMIN_FAILS_PER_MINUTE = 8


def require_client(value: str, *, enforce_local: bool = True):
    """`enforce_local=False`: endpoints antics (p. ex. el verificador) que en local no han tingut mai guarda; en remot sí."""

    def dep(request: Request) -> None:
        s = get_settings()
        origin = request.headers.get("origin")
        if not s.is_remote and not enforce_local:
            return
        if s.is_remote:
            if not origin or origin not in s.cors_origins:
                raise HTTPException(403, "Origen no permès")
        else:
            if (request.url.hostname or "").lower() not in LOCAL_HOSTS:
                raise HTTPException(403, "Només s'accepta des de localhost")
            if origin and origin not in s.cors_origins:
                raise HTTPException(403, "Origen no permès")
        if request.headers.get(CLIENT_HEADER) != value:
            raise HTTPException(403, f"Falta la capçalera X-DADA-Client: {value}")

    return dep


def _digest(text: str) -> bytes:
    return hashlib.sha256(text.encode("utf-8")).digest()


def admin_presented(request: Request) -> bool:
    """Cert si la petició porta un token d'administració vàlid (no llança errors)."""
    token = get_settings().admin_token
    header = request.headers.get("authorization", "")
    if token is None or not header.lower().startswith("bearer "):
        return False
    return hmac.compare_digest(_digest(header[7:].strip()), _digest(token.get_secret_value()))


def require_admin_if_remote(request: Request) -> None:
    """Dades que en local són per a una sola persona i en remot són d'altri (p. ex. l'historial del verificador)."""
    if get_settings().is_remote:
        require_admin(request)


def require_admin(request: Request) -> None:
    s = get_settings()
    if s.admin_token is None:
        if s.is_remote:  # la configuració ja ho impedeix; doble seguretat
            raise HTTPException(403, "Administració no configurada")
        return
    key = f"admin-fail:{client_ip(request)}"
    if limiter.count(key) >= ADMIN_FAILS_PER_MINUTE:
        raise HTTPException(429, "Massa intents. Espera un minut.", headers={"Retry-After": "60"})
    if not admin_presented(request):
        limiter.record(key)
        raise HTTPException(401, "Cal el token d'administració", headers={"WWW-Authenticate": "Bearer"})

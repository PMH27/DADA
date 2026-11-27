"""Claus d'accés per informe/afirmació (ADR 0011).

Els ids són seqüencials: en remot, qui no té la clau no pot llegir l'informe d'un altre. La clau és un HMAC-SHA256 de `tipus:id` amb
`APP_SECRET`, retallat a 24 hex (96 bits); no es desa res a la BD i funciona amb els informes que ja hi ha. En local no s'exigeix.
"""

import hashlib
import hmac

from fastapi import HTTPException, Request

from dada.core.config import get_settings
from dada.core.guards import admin_presented


def _secret() -> bytes:
    s = get_settings()
    return (s.app_secret.get_secret_value() if s.app_secret else "dada-local-sense-secret").encode("utf-8")


def sign(kind: str, ident: int) -> str:
    return hmac.new(_secret(), f"{kind}:{ident}".encode(), hashlib.sha256).hexdigest()[:24]


def issue(kind: str, ident: int | None) -> str | None:
    """Clau per posar a la resposta de creació (només en remot)."""
    return sign(kind, ident) if get_settings().is_remote and ident is not None else None


def require_key(kind: str, ident: int, key: str | None, request: Request | None = None) -> None:
    """En remot, 404 (no 403: no es revela si l'id existeix) si la clau falta o no coincideix. L'administrador (token) hi accedeix sense clau."""
    if not get_settings().is_remote:
        return
    if request is not None and admin_presented(request):
        return
    if not key or not hmac.compare_digest(key, sign(kind, ident)):
        raise HTTPException(404, "No trobat (potser s'ha purgat per retenció o falta la clau d'accés).")

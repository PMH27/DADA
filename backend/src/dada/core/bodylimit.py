"""Límit de mida de la petició (ASGI pur, també per a cossos sense `Content-Length`). Només en desplegament remot."""

import json


class BodyLimitMiddleware:
    def __init__(self, app, max_bytes: int, overrides: dict[str, int] | None = None) -> None:  # noqa: ANN001
        self.app = app
        self.max_bytes = max_bytes
        self.overrides = overrides or {}  # ruta exacta → límit propi (p. ex. la pujada d'àudio per transcriure)

    async def _reject(self, send) -> None:  # noqa: ANN001
        body = json.dumps({"detail": "La petició és massa gran."}).encode()
        await send({
            "type": "http.response.start", "status": 413,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        })
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        max_bytes = self.overrides.get(scope.get("path", ""), self.max_bytes)
        for name, value in scope.get("headers", []):
            if name == b"content-length" and value.isdigit() and int(value) > max_bytes:
                return await self._reject(send)
        received = 0
        started = False
        too_large = False

        async def limited_receive():
            nonlocal received, too_large
            if too_large:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > max_bytes:
                    too_large = True  # l'app veu una desconnexió i deixa de llegir; la resposta 413 la donem aquí
                    return {"type": "http.disconnect"}
            return message

        async def tracking_send(message) -> None:  # noqa: ANN001
            nonlocal started
            if too_large and not started:
                return  # qualsevol resposta de l'app a un cos truncat (400, 422…) se substitueix pel 413
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except Exception:
            if not too_large:
                raise
        if too_large and not started:
            started = True
            await self._reject(send)

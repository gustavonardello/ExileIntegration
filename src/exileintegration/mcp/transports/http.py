"""Proteção do transporte Streamable HTTP: só loopback, sem Origin, token Bearer e limite por minuto."""
import secrets
import time


class LocalGuard:
    def __init__(self, app, token: str):
        self.app, self.token, self.hits = app, token, []

    async def __call__(self, scope, receive, send):
        if scope["type"] == "websocket":  # O Gateway não usa; sem isto passaria sem token.
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        host = headers.get(b"host", b"").decode("ascii", "ignore").split(":")[0]
        origin = headers.get(b"origin")
        auth = headers.get(b"authorization", b"")
        now = time.monotonic()
        self.hits = [t for t in self.hits if now - t < 60]
        status = 200
        if host not in ("127.0.0.1", "localhost") or origin:
            status = 403
        elif not secrets.compare_digest(auth, b"Bearer " + self.token.encode()):
            status = 401
        elif len(self.hits) >= 60:
            status = 429
        if status != 200:
            await send({"type": "http.response.start", "status": status,
                        "headers": [(b"content-type", b"text/plain"), (b"cache-control", b"no-store")]})
            await send({"type": "http.response.body", "body": b"request denied"})
            return
        self.hits.append(now)
        await self.app(scope, receive, send)

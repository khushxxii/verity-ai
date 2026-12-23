"""Request id, access log, security headers and the CSRF origin check, as plain ASGI.

Starlette's BaseHTTPMiddleware is avoided because it interferes with streamed responses.
"""

import hmac
import time
from uuid import uuid4

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from verity.errors import PayloadTooLargeError
from verity.logs import get_logger

logger = get_logger("verity.access")

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    "Referrer-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


class RequestMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        public_origin: str,
        max_body_bytes: int,
        proxy_secret: str | None = None,
    ):
        self._app = app
        self._public_origin = public_origin
        self._max_body_bytes = max_body_bytes
        self._proxy_secret = proxy_secret

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request_id = uuid4().hex
        started = time.perf_counter()
        status = 500
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)

        received = 0

        async def limited_receive() -> Message:
            # A chunked upload declares no length, so the bytes are counted as they arrive.
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self._max_body_bytes:
                raise PayloadTooLargeError("The request is too large.")
            return message

        async def send_with_headers(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                for name, value in _SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                headers.setdefault("Cache-Control", "no-store")
            await send(message)

        try:
            refusal = self._refusal(scope)
            if refusal:
                await refusal(scope, receive, send_with_headers)
            else:
                await self._app(scope, limited_receive, send_with_headers)
        finally:
            # The path is logged without its query string, which can hold search text.
            logger.info(
                "request",
                method=scope["method"],
                path=scope["path"],
                status=status,
                duration_ms=round((time.perf_counter() - started) * 1000),
            )

    def _refusal(self, scope: Scope) -> JSONResponse | None:
        if self._proxy_secret and not scope["path"].startswith("/api/health/"):
            given = Headers(scope=scope).get("x-proxy-secret", "")
            if not hmac.compare_digest(given.encode(), self._proxy_secret.encode()):
                return _error(403, "direct_access", "Use the web application instead.")
        if self._is_cross_site_write(scope):
            return _error(
                403, "cross_site_request", "This request came from another site and was refused."
            )
        length = Headers(scope=scope).get("content-length", "0")
        if not length.isdigit() or int(length) > self._max_body_bytes:
            return _error(413, "file_too_large", "The request is too large.")
        return None

    def _is_cross_site_write(self, scope: Scope) -> bool:
        """SameSite=Lax on the cookie is the first defence against CSRF. This is the second.

        Browsers send Origin with every cross-origin write. Clients without it, such as scripts,
        carry no ambient cookie and are allowed.
        """
        if scope["method"] in _SAFE_METHODS:
            return False
        origin = Headers(scope=scope).get("origin")
        return origin is not None and origin != self._public_origin


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)

"""Shared request protections for the local ResumeForge web interface."""

from __future__ import annotations

import hmac
import secrets
from http.cookies import SimpleCookie
from typing import Any
from urllib.parse import parse_qs

CSRF_COOKIE_NAME = "resumeforge_csrf"
CSRF_FORM_FIELD = "csrf_token"
CSRF_HEADER_NAME = b"x-csrf-token"

DEFAULT_MAX_BODY_BYTES = 2 * 1024 * 1024
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
]


class RequestSecurityMiddleware:
    """Enforce request-size and double-submit-cookie CSRF protections."""

    def __init__(
        self,
        app: Any,
        *,
        max_body_bytes: int = DEFAULT_MAX_BODY_BYTES,
    ) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(
        self,
        scope: dict[str, Any],
        receive: Any,
        send: Any,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET").upper()
        cookie_token = self._read_cookie_token(scope)
        token = cookie_token

        if method in UNSAFE_METHODS:
            content_length = self._header(scope, b"content-length")

            if content_length:
                try:
                    declared_length = int(content_length)
                except ValueError:
                    await self._reject(send, 400, "Invalid Content-Length.")
                    return

                if declared_length < 0:
                    await self._reject(send, 400, "Invalid Content-Length.")
                    return

                if declared_length > self.max_body_bytes:
                    await self._reject(send, 413, "Request body is too large.")
                    return

            body = bytearray()

            while True:
                message = await receive()

                if message["type"] == "http.disconnect":
                    return

                if message["type"] != "http.request":
                    continue

                body.extend(message.get("body", b""))

                if len(body) > self.max_body_bytes:
                    await self._reject(send, 413, "Request body is too large.")
                    return

                if not message.get("more_body", False):
                    break

            supplied_token = self._header(scope, CSRF_HEADER_NAME)

            if supplied_token is None:
                content_type = self._header(scope, b"content-type") or b""
                if not content_type.lower().startswith(b"application/x-www-form-urlencoded"):
                    await self._reject(
                        send,
                        415,
                        "Unsupported form content type.",
                    )
                    return

                try:
                    form_data = parse_qs(
                        bytes(body).decode("utf-8"),
                        keep_blank_values=True,
                        strict_parsing=False,
                    )
                except UnicodeDecodeError:
                    await self._reject(send, 400, "Form data must be UTF-8.")
                    return

                submitted_tokens = form_data.get(CSRF_FORM_FIELD, [])

                if len(submitted_tokens) != 1:
                    await self._reject(send, 403, "CSRF validation failed.")
                    return

                supplied_token = submitted_tokens[0].encode("utf-8")

            if not cookie_token or not supplied_token:
                await self._reject(send, 403, "CSRF validation failed.")
                return

            try:
                token_matches = hmac.compare_digest(
                    cookie_token.encode("ascii"),
                    supplied_token.decode("ascii").encode("ascii"),
                )
            except (UnicodeDecodeError, UnicodeEncodeError):
                token_matches = False

            if not token_matches:
                await self._reject(send, 403, "CSRF validation failed.")
                return

            token = cookie_token

            async def replay_receive() -> dict[str, Any]:
                nonlocal body
                current_body = bytes(body)
                body = bytearray()
                return {
                    "type": "http.request",
                    "body": current_body,
                    "more_body": False,
                }

            downstream_receive = replay_receive
        else:
            if not token or len(token) < 32:
                token = secrets.token_urlsafe(32)

            downstream_receive = receive

        state = scope.setdefault("state", {})
        state["csrf_token"] = token

        async def send_with_security_headers(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                existing_names = {name.lower() for name, _ in headers}

                for name, value in SECURITY_HEADERS:
                    if name not in existing_names:
                        headers.append((name, value))

                if not cookie_token:
                    cookie_value = (
                        f"{CSRF_COOKIE_NAME}={token}; "
                        "Path=/; Max-Age=604800; HttpOnly; SameSite=Strict"
                    ).encode("ascii")
                    headers.append((b"set-cookie", cookie_value))

                message["headers"] = headers

            await send(message)

        await self.app(scope, downstream_receive, send_with_security_headers)

    @staticmethod
    def _header(scope: dict[str, Any], name: bytes) -> bytes | None:
        """Return one request header value, if present."""
        target = name.lower()

        for header_name, value in scope.get("headers", []):
            if header_name.lower() == target:
                return value

        return None

    @staticmethod
    def _read_cookie_token(scope: dict[str, Any]) -> str | None:
        """Read the CSRF cookie without trusting malformed cookie values."""
        cookie_header = RequestSecurityMiddleware._header(scope, b"cookie")

        if not cookie_header:
            return None

        try:
            cookie = SimpleCookie()
            cookie.load(cookie_header.decode("latin-1"))
            morsel = cookie.get(CSRF_COOKIE_NAME)

            if morsel is None:
                return None

            value = morsel.value
            if len(value) < 32 or len(value) > 128:
                return None

            value.encode("ascii")
            return value
        except (UnicodeEncodeError, ValueError):
            return None

    @staticmethod
    async def _reject(send: Any, status_code: int, message: str) -> None:
        """Return a small plain-text error response."""
        body = message.encode("utf-8")
        headers = [
            (b"content-type", b"text/plain; charset=utf-8"),
            (b"content-length", str(len(body)).encode("ascii")),
            *SECURITY_HEADERS,
            (b"cache-control", b"no-store"),
        ]

        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": headers,
            }
        )
        await send(
            {
                "type": "http.response.body",
                "body": body,
                "more_body": False,
            }
        )

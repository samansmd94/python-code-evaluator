"""Per-route request byte limits enforced before JSON parsing."""

import json

from .custom_limits import (
    MAX_CUSTOM_EVALUATION_BODY_BYTES,
    MAX_FUNCTION_INSPECTION_BODY_BYTES,
    MAX_IMPORTED_SUITE_BYTES,
)
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_SUBMISSION_BODY_BYTES = 256 * 1024
_LIMITED_POST_ROUTES = {
    "/api/submissions": MAX_SUBMISSION_BODY_BYTES,
    "/api/custom-evaluations/inspect": MAX_FUNCTION_INSPECTION_BODY_BYTES,
    "/api/custom-evaluations/test-suites/validate": max(
        MAX_IMPORTED_SUITE_BYTES, MAX_CUSTOM_EVALUATION_BODY_BYTES
    ),
    # Reserved budget for Phase 2D; this POST route is not exposed yet.
    "/api/custom-evaluations": MAX_CUSTOM_EVALUATION_BODY_BYTES,
}


class SubmissionBodyLimitMiddleware:
    """Bound selected request bodies while preserving unrelated endpoints."""

    def __init__(self, app: ASGIApp, max_bytes: int | None = None) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        route_limit = (
            self.max_bytes
            if self.max_bytes is not None
            else _LIMITED_POST_ROUTES.get(scope.get("path", ""))
        )
        if (
            scope["type"] != "http"
            or scope.get("method") != "POST"
            or route_limit is None
        ):
            await self.app(scope, receive, send)
            return

        content_length = _content_length(scope)
        if content_length is not None and content_length > route_limit:
            await _send_too_large(send, route_limit, scope.get("path", ""))
            return

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue

            chunk = message.get("body", b"")
            if len(body) + len(chunk) > route_limit:
                await _send_too_large(send, route_limit, scope.get("path", ""))
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        buffered_body = bytes(body)
        delivered = False

        async def replay_body() -> Message:
            nonlocal delivered
            if delivered:
                return {"type": "http.disconnect"}
            delivered = True
            return {
                "type": "http.request",
                "body": buffered_body,
                "more_body": False,
            }

        await self.app(scope, replay_body, send)


def _content_length(scope: Scope) -> int | None:
    raw_length = next(
        (value for key, value in scope.get("headers", []) if key.lower() == b"content-length"),
        None,
    )
    if raw_length is None:
        return None
    try:
        length = int(raw_length)
    except ValueError:
        return None
    return length if length >= 0 else None


async def _send_too_large(send: Send, max_bytes: int, path: str = "") -> None:
    # Custom endpoints use stable machine-readable errors; preserve the
    # historical official submission response shape.
    message = (
        "Request body exceeds the configured size limit "
        f"({max_bytes} bytes)."
    )
    if path.startswith("/api/custom-evaluations"):
        code = (
            "source_too_large"
            if path == "/api/custom-evaluations/inspect"
            else "test_suite_too_large"
            if path == "/api/custom-evaluations/test-suites/validate"
            else "request_too_large"
        )
        detail: str | dict[str, str] = {"code": code, "message": message}
    else:
        detail = message
    body = json.dumps({"detail": detail}).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})

"""One error shape for every route, a request id on every response, and an origin check."""

import secrets
from collections.abc import Awaitable, Callable, Mapping
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

_CODES = {
    400: "bad_request",
    401: "no_session",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    422: "invalid_request",
    429: "quota_exceeded",
    503: "unavailable",
}
_RETRYABLE = {429, 503}
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _envelope(
    request: Request, status_code: int, message: str, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        headers=headers,
        status_code=status_code,
        content={
            "code": _CODES.get(status_code, "error"),
            "message": message,
            "request_id": getattr(request.state, "request_id", None),
            "retryable": status_code in _RETRYABLE,
        },
    )


def install(app: FastAPI, allowed_origins: tuple[str, ...]) -> None:
    allowed = {origin.rstrip("/") for origin in allowed_origins}

    @app.middleware("http")
    async def request_scope(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = "req_" + secrets.token_hex(8)
        origin = request.headers.get("origin")
        if request.method not in _SAFE_METHODS and origin is not None:
            # A browser sends Origin on cross-site writes. The session cookie alone must
            # not be enough for another site to act on a visitor's behalf.
            same_host = urlsplit(origin).netloc == request.headers.get("host")
            if not same_host and origin.rstrip("/") not in allowed:
                response: Response = _envelope(request, 403, "origin not allowed")
                response.headers["X-Request-ID"] = request.state.request_id
                return response
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        # Headers set by the route, such as Retry-After, reach the client.
        return _envelope(request, exc.status_code, str(exc.detail), exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'][1:]) or 'body'}: {error['msg']}"
            for error in exc.errors()[:5]
        )
        return _envelope(request, 422, problems)

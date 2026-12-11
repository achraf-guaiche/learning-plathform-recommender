"""Every error response has the same shape."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from starlette.exceptions import HTTPException

from app.services.rate_limit import RateLimited

logger = logging.getLogger(__name__)


def _error(request: Request, status: int, code: str, message: str, **extra: object) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    body = {"code": code, "message": message, "request_id": request_id, **extra}
    return JSONResponse({"error": body}, status_code=status)


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)  # noqa: S101 (narrows the type for mypy)
    response = _error(request, exc.status_code, f"http_{exc.status_code}", str(exc.detail))
    response.headers.update(exc.headers or {})
    return response


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    # The rejected input is left out: it may contain a password.
    fields = [{"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()]
    return _error(request, 422, "validation_error", "Some values are invalid", fields=fields)


async def _rate_limited(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RateLimited)  # noqa: S101
    response = _error(request, 429, "rate_limited", "Too many attempts. Try again later.")
    response.headers["Retry-After"] = str(exc.retry_after_s)
    return response


async def _redis_down(request: Request, exc: Exception) -> JSONResponse:
    logger.error("redis unavailable", extra={"error": type(exc).__name__})
    return _error(request, 503, "unavailable", "Temporarily unavailable. Try again later.")


async def _unexpected_error(request: Request, _: Exception) -> JSONResponse:
    return _error(request, 500, "internal_error", "Something went wrong")


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(RateLimited, _rate_limited)
    app.add_exception_handler(RedisError, _redis_down)
    app.add_exception_handler(Exception, _unexpected_error)

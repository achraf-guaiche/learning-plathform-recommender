"""Every error response has the same shape."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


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


async def _unexpected_error(request: Request, _: Exception) -> JSONResponse:
    return _error(request, 500, "internal_error", "Something went wrong")


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(Exception, _unexpected_error)

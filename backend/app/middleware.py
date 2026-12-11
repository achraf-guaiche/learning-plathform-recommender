import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.logs import request_id_var
from app.metrics import observe_request

logger = logging.getLogger("app.request")

# A client id is accepted only in this form, so it cannot inject text in the logs.
_REQUEST_ID = re.compile(r"[A-Za-z0-9-]{1,64}")


def route_template(scope: Scope) -> str:
    """The route, such as /api/v1/contents/{content_id}: never the real path, which holds ids.

    A route included with a prefix only knows its own part (/contents/{content_id}), so the
    prefix is taken from the requested path.
    """
    route = scope.get("route")
    template = getattr(route, "path_format", None)
    if template is None:
        return "unmatched"
    try:
        own_part = template.format(**{k: str(v) for k, v in scope["path_params"].items()})
    except (KeyError, IndexError, ValueError):
        return str(template)
    path: str = scope["path"]
    return path.removesuffix(own_part) + template if path.endswith(own_part) else str(template)


class RequestLogMiddleware:
    """Gives each request an id and logs it once, without its query string."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        received = Headers(scope=scope).get("x-request-id", "")
        request_id = received if _REQUEST_ID.fullmatch(received) else uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_var.set(request_id)
        start = time.perf_counter()
        status = 500

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["x-request-id"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            duration = time.perf_counter() - start
            observe_request(scope["method"], route_template(scope), status, duration)
            # Health probes run every few seconds: keep them out of the normal logs.
            quiet = "/health/" in scope["path"] and status < 500
            logger.log(
                logging.DEBUG if quiet else logging.INFO,
                "request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status,
                    "duration_ms": round(duration * 1000, 1),
                },
            )
            request_id_var.reset(token)

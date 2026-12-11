from fastapi import APIRouter, Response

from app.schemas.health import Liveness, Readiness
from app.services import health

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def live() -> Liveness:
    """The process is running."""
    return Liveness()


@router.get("/ready", responses={503: {"model": Readiness}})
async def ready(response: Response) -> Readiness:
    """The services the API depends on are reachable."""
    result = await health.readiness()
    response.headers["Cache-Control"] = "no-store"
    if result.status != "ready":
        response.status_code = 503
    return result

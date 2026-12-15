from fastapi import APIRouter, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.metrics import registry

router = APIRouter()


# Outside /api: the frontend only forwards /api, so browsers cannot reach it.
@router.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return Response(generate_latest(registry()), media_type=CONTENT_TYPE_LATEST)

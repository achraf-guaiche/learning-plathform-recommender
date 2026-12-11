from fastapi import APIRouter

from app.dependencies import Auth
from app.schemas.topics import Topic
from app.services.topics import TOPICS

router = APIRouter(prefix="/topics", tags=["topics"])


@router.get("")
def list_topics(_: Auth) -> list[Topic]:
    return [Topic(id=id_, label=label) for id_, label in TOPICS.items()]

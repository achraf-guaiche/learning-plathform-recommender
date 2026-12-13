import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.dependencies import Auth, Db, no_store
from app.routers.catalog import for_learner
from app.schemas.catalog import ContentSummary
from app.schemas.recommendations import Recommendations, RecommendedItem
from app.services import catalog, recommendations

# Not stored by browsers: the lists are personal.
router = APIRouter(tags=["recommendations"], dependencies=[Depends(no_store)])

Limit = Annotated[int | None, Query(ge=1, le=50)]


def _out(db: Db, user_id: uuid.UUID, found: recommendations.Found) -> Recommendations:
    contents = catalog.published_by_id(db, [uuid.UUID(item.content_id) for item in found.items])
    shown = [item for item in found.items if uuid.UUID(item.content_id) in contents]
    cards = for_learner(
        db, ContentSummary, user_id, [contents[uuid.UUID(item.content_id)] for item in shown]
    )
    return Recommendations(
        recommendation_id=found.recommendation_id,
        algorithm=found.algorithm,
        config_version=found.version,
        items=[
            RecommendedItem(content_id=card.id, score=item.score, reason=item.reason, content=card)
            for item, card in zip(shown, cards, strict=True)
        ],
    )


@router.get("/recommendations")
def recommend(current: Auth, db: Db, limit: Limit = None) -> Recommendations:
    """For the person asking, from the published algorithm. Without `limit`, its own length."""
    return _out(db, current.user.id, recommendations.for_user(db, current.user, limit))


@router.get("/contents/{content_id}/similar")
def similar(content_id: uuid.UUID, current: Auth, db: Db, limit: Limit = None) -> Recommendations:
    """Contents that share tags with this one."""
    content = catalog.get_published(db, content_id)
    if content is None:
        raise HTTPException(404, "This content does not exist")
    return _out(db, current.user.id, recommendations.similar_to(db, current.user, content, limit))

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.dependencies import Auth, Db, no_store
from app.routers.catalog import with_own
from app.schemas.recommendations import Recommendations, RecommendedItem
from app.services import recommendations
from app.services.cards import cards

# Not stored by browsers: the lists are personal.
router = APIRouter(tags=["recommendations"], dependencies=[Depends(no_store)])

Limit = Annotated[int | None, Query(ge=1, le=50)]


def _out(db: Db, user_id: uuid.UUID, found: recommendations.Found) -> Recommendations:
    contents = with_own(db, user_id, [item.content.model_copy() for item in found.items])
    return Recommendations(
        recommendation_id=found.recommendation_id,
        algorithm=found.algorithm,
        config_version=found.version,
        items=[
            RecommendedItem(content_id=card.id, score=item.score, reason=item.reason, content=card)
            for item, card in zip(found.items, contents, strict=True)
        ],
    )


@router.get("/recommendations")
def recommend(current: Auth, db: Db, limit: Limit = None) -> Recommendations:
    """For the person asking, from the published algorithm. Without `limit`, its own length."""
    return _out(db, current.user.id, recommendations.for_user(db, current.user, limit))


@router.get("/contents/{content_id}/similar")
def similar(content_id: uuid.UUID, current: Auth, db: Db, limit: Limit = None) -> Recommendations:
    """Contents that share tags with this one."""
    card = cards.published(db, [str(content_id)]).get(str(content_id))
    if card is None:
        raise HTTPException(404, "This content does not exist")
    found = recommendations.similar_to(db, current.user, card.summary, limit)
    return _out(db, current.user.id, found)

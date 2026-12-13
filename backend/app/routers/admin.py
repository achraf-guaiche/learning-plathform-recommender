"""Every admin route is mounted on this router, so none can be left open by mistake."""

import tempfile
import uuid
from enum import Enum
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.dependencies import (
    AdminAuth,
    CurrentAuth,
    Db,
    DeveloperAuth,
    no_store,
    require_admin,
    require_developer,
)
from app.models import Content, Status
from app.recommenders import registry
from app.recommenders.options import ListOptions
from app.schemas.admin_content import AdminContent, AdminContentPage, ContentInput
from app.schemas.algorithms import (
    AlgorithmOut,
    ConfigInput,
    ConfigOut,
    ModelRunOut,
    ModelRunPage,
)
from app.schemas.audit import AuditEntryOut, AuditPage
from app.schemas.evaluations import EvaluationInput, EvaluationOut
from app.schemas.users import RoleInput, UserOut, UserPage, UserSearch
from app.services import admin_content, audit, configs, evaluation, files, training, users

# Developers and admins by default; add require_admin to a route to restrict it further.
router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_developer), Depends(no_store)],
)


@router.get("/audit-log", dependencies=[Depends(require_admin)])
def audit_log(
    db: Db,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
) -> AuditPage:
    entries, next_before = audit.list_entries(db, limit, before)
    return AuditPage(
        items=[AuditEntryOut.model_validate(entry) for entry in entries], next_before=next_before
    )


# Accounts: admins only.

USER_TAG: list[str | Enum] = ["admin: users"]


@router.post("/users/search", tags=USER_TAG, dependencies=[Depends(require_admin)])
def search_users(body: UserSearch, db: Db) -> UserPage:
    """Accounts by email. A POST, as addresses of pages are kept in logs and histories."""
    items, total = users.search(db, body.text, body.role, body.page, body.page_size)
    return UserPage(
        items=[UserOut.model_validate(item) for item in items],
        total=total,
        page=body.page,
        page_size=body.page_size,
    )


@router.put("/users/{user_id}/role", tags=USER_TAG)
def change_role(user_id: uuid.UUID, body: RoleInput, current: AdminAuth, db: Db) -> UserOut:
    """Applies from the next request of this person."""
    try:
        user = users.find_by_id(db, user_id)
        users.change_role(db, user, body.role, current.user.id)
    except users.UserNotFound:
        raise HTTPException(404, "This account does not exist.") from None
    except users.OwnRole:
        raise HTTPException(409, "You cannot change your own role. Ask another admin.") from None
    except users.NotAdmin:
        raise HTTPException(403, "You are no longer an admin.") from None
    return UserOut.model_validate(user)


# Algorithms: developers and admins.

ALGORITHM_TAG: list[str | Enum] = ["admin: algorithms"]


@router.get("/algorithms", tags=ALGORITHM_TAG)
def list_algorithms() -> list[AlgorithmOut]:
    return [
        AlgorithmOut(
            name=algorithm.name,
            label=algorithm.label,
            family=algorithm.family,
            description=algorithm.description,
            params_schema=algorithm.params_model.model_json_schema(),
            options_schema=ListOptions.model_json_schema(),
        )
        for algorithm in registry.all_algorithms()
    ]


def _invalid(part: str, exc: ValidationError) -> RequestValidationError:
    return RequestValidationError(
        [{**error, "loc": ("body", part, *error["loc"])} for error in exc.errors()]
    )


@router.post("/configs", status_code=201, tags=ALGORITHM_TAG)
def save_config(body: ConfigInput, current: DeveloperAuth, db: Db) -> ConfigOut:
    """A new version of the settings, which can never be changed afterwards."""
    try:
        config = configs.save(db, body.algorithm, body.params, current.user.id, body.options)
    except registry.UnknownAlgorithm:
        error = {
            "type": "value_error",
            "loc": ("body", "algorithm"),
            "msg": "This algorithm does not exist",
        }
        raise RequestValidationError([error]) from None
    except ValidationError as exc:
        raise _invalid("params", exc) from None
    except configs.InvalidOptions as exc:
        raise _invalid("options", exc.details) from None
    return ConfigOut.model_validate(config)


@router.post("/configs/{config_id}/train", status_code=202, tags=ALGORITHM_TAG)
def train_config(config_id: uuid.UUID, db: Db) -> ModelRunOut:
    """Train in the background. Asking again before the end returns the same training."""
    try:
        return ModelRunOut.of(training.request(db, config_id))
    except training.UnknownConfig:
        raise HTTPException(404, "This configuration does not exist") from None


@router.post("/configs/{config_id}/publish", tags=ALGORITHM_TAG)
def publish_config(
    config_id: uuid.UUID, current: Annotated[CurrentAuth, Depends(require_admin)], db: Db
) -> ConfigOut:
    """Give learners this version, at once. It needs a trained model."""
    try:
        return ConfigOut.model_validate(configs.publish(db, config_id, current.user.id))
    except configs.UnknownConfig:
        raise HTTPException(404, "This configuration does not exist") from None
    except configs.NotTrained:
        raise HTTPException(409, "Train this configuration before publishing it") from None


@router.get("/model-runs", tags=ALGORITHM_TAG)
def list_model_runs(
    db: Db,
    config_id: uuid.UUID | None = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> ModelRunPage:
    """Trainings, latest first."""
    runs, total = training.list_runs(db, config_id, page, page_size)
    items = [ModelRunOut.of(run) for run in runs]
    return ModelRunPage(items=items, total=total, page=page, page_size=page_size)


@router.post("/evaluations", status_code=202, tags=ALGORITHM_TAG)
def start_evaluation(body: EvaluationInput, current: DeveloperAuth, db: Db) -> EvaluationOut:
    """Compare configurations on past data, in the background. Popularity and Random are added."""
    try:
        run = evaluation.request(
            db,
            body.config_ids,
            current.user.id,
            part=body.part,
            split=body.split,
            k=body.k,
            seed=body.seed,
            data_cutoff=body.data_cutoff,
        )
    except evaluation.UnknownConfig:
        raise HTTPException(404, "One of these configurations does not exist") from None
    except evaluation.Busy:
        raise HTTPException(409, "Another evaluation is not finished yet") from None
    except evaluation.TestAlreadyUsed as exc:
        message = f"Already measured on the test part: {exc}. Save a new version to use it again"
        raise HTTPException(409, message) from None
    return EvaluationOut.of(run)


@router.get("/evaluations/{evaluation_id}", tags=ALGORITHM_TAG)
def get_evaluation(evaluation_id: uuid.UUID, db: Db) -> EvaluationOut:
    """Its progress, then its results."""
    run = evaluation.find(db, evaluation_id)
    if run is None:
        raise HTTPException(404, "This evaluation does not exist")
    return EvaluationOut.of(run, evaluation.results(db, run.id))


# Contents: admins only.

CONTENT_TAG: list[str | Enum] = ["admin: contents"]


def _refused(exc: admin_content.Refused) -> Exception:
    if exc.field is not None:
        error = {"type": "value_error", "loc": ("body", exc.field), "msg": exc.message}
        return RequestValidationError([error])
    return HTTPException(exc.status, exc.message)


def _content(db: Session, content_id: uuid.UUID) -> Content:
    content = admin_content.get(db, content_id)
    if content is None:
        raise HTTPException(404, "This content does not exist")
    return content


@router.get("/contents", tags=CONTENT_TAG)
def list_contents(
    _: AdminAuth,
    db: Db,
    status: Annotated[list[Status], Query(max_length=3)] = [],  # noqa: B006
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> AdminContentPage:
    items, total = admin_content.list_contents(db, status, q, page, page_size)
    return AdminContentPage(
        items=[AdminContent.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/contents", status_code=201, tags=CONTENT_TAG)
def create_content(body: ContentInput, _: AdminAuth, db: Db) -> AdminContent:
    """A new draft. Send its file with PUT /admin/contents/{id}/file."""
    try:
        return AdminContent.model_validate(admin_content.create(db, body))
    except admin_content.Refused as exc:
        raise _refused(exc) from None


@router.get("/contents/{content_id}", tags=CONTENT_TAG)
def get_content(content_id: uuid.UUID, _: AdminAuth, db: Db) -> AdminContent:
    return AdminContent.model_validate(_content(db, content_id))


@router.put("/contents/{content_id}", tags=CONTENT_TAG)
def update_content(content_id: uuid.UUID, body: ContentInput, _: AdminAuth, db: Db) -> AdminContent:
    try:
        content = admin_content.update(db, _content(db, content_id), body)
    except admin_content.Refused as exc:
        raise _refused(exc) from None
    return AdminContent.model_validate(content)


@router.put(
    "/contents/{content_id}/file",
    tags=CONTENT_TAG,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def upload_file(
    content_id: uuid.UUID, request: Request, _: AdminAuth, db: Db
) -> AdminContent:
    """The raw file as the request body: an MP4 for a video, a PDF for a document.

    Checked while it arrives: its first bytes must match the content's type, and it stops at
    the size limit. Replaces the previous file, if any.
    """
    content = await run_in_threadpool(_content, db, content_id)
    limit = files.max_bytes(content.type)
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, files.too_large(content.type).message)
    size = 0
    head = b""
    with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as spool:
        try:
            async for chunk in request.stream():
                if len(head) < 16:
                    head = (head + chunk)[:16]
                    if len(head) >= 16:
                        files.check_head(content.type, head)
                size += len(chunk)
                if size > limit:
                    raise files.too_large(content.type)
                spool.write(chunk)
            if size == 0:
                raise files.FileRefused(422, "The file is empty.")
            files.check_head(content.type, head)
        except files.FileRefused as exc:
            raise HTTPException(exc.status, exc.message) from None
        content = await run_in_threadpool(admin_content.attach_file, db, content, spool, size)
    return AdminContent.model_validate(content)


@router.post("/contents/{content_id}/publish", tags=CONTENT_TAG)
def publish_content(content_id: uuid.UUID, current: AdminAuth, db: Db) -> AdminContent:
    try:
        content = admin_content.publish(db, _content(db, content_id), current.user.id)
    except admin_content.Refused as exc:
        raise _refused(exc) from None
    return AdminContent.model_validate(content)


@router.post("/contents/{content_id}/hide", tags=CONTENT_TAG)
def hide_content(content_id: uuid.UUID, current: AdminAuth, db: Db) -> AdminContent:
    try:
        content = admin_content.hide(db, _content(db, content_id), current.user.id)
    except admin_content.Refused as exc:
        raise _refused(exc) from None
    return AdminContent.model_validate(content)


@router.delete("/contents/{content_id}", status_code=204, tags=CONTENT_TAG)
def delete_content(content_id: uuid.UUID, current: AdminAuth, db: Db) -> None:
    admin_content.delete(db, _content(db, content_id), current.user.id)

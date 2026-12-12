from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from rq import Retry

from app.config import get_settings
from app.dependencies import Auth, Db, cookie_name, no_store
from app.jobs import send_password_reset
from app.models import User
from app.queueing import get_queue
from app.schemas.auth import (
    Account,
    ConsentRequest,
    DeleteAccountRequest,
    InterestsRequest,
    LoginRequest,
    Message,
    RegisterRequest,
    ResetConfirmRequest,
    ResetRequest,
)
from app.services import auth, catalog, rate_limit, users

router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(no_store)])


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _account(user: User, token: str) -> Account:
    return Account(
        id=user.id,
        email=user.email,
        role=user.role,
        interests=user.interests,
        onboarded=user.onboarded_at is not None,
        consent=None if user.consent_answered_at is None else user.consent_at is not None,
        csrf_token=auth.csrf_token(token),
    )


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        cookie_name(),
        token,
        max_age=int(auth.SESSION_LIFETIME.total_seconds()),
        path="/",
        secure=get_settings().cookie_secure,
        httponly=True,
        samesite="lax",
    )


def _delete_cookie(response: Response) -> None:
    response.delete_cookie(
        cookie_name(),
        path="/",
        secure=get_settings().cookie_secure,
        httponly=True,
        samesite="lax",
    )


@router.post("/register", status_code=201)
def register(body: RegisterRequest, request: Request, response: Response, db: Db) -> Account:
    rate_limit.REGISTER_IP.hit(_ip(request))
    try:
        user, token = auth.register(db, body.email, body.password.get_secret_value())
    except auth.EmailTaken:
        raise HTTPException(409, "An account already uses this email") from None
    _set_cookie(response, token)
    return _account(user, token)


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, db: Db) -> Account:
    ip = _ip(request)
    rate_limit.LOGIN_IP.hit(ip)
    rate_limit.LOGIN_EMAIL_IP.hit(body.email, ip)
    rate_limit.LOGIN_EMAIL.hit(body.email)
    try:
        user, token = auth.log_in(
            db, body.email, body.password.get_secret_value(), request.cookies.get(cookie_name())
        )
    except auth.InvalidCredentials:
        raise HTTPException(401, "Wrong email or password") from None
    rate_limit.LOGIN_EMAIL_IP.clear(body.email, ip)
    _set_cookie(response, token)
    return _account(user, token)


@router.post("/logout", status_code=204)
def logout(current: Auth, response: Response, db: Db) -> None:
    auth.log_out(db, current.session_token)
    _delete_cookie(response)


@router.get("/me")
def me(current: Auth) -> Account:
    return _account(current.user, current.session_token)


@router.put("/me/interests")
def choose_interests(body: InterestsRequest, current: Auth, db: Db) -> Account:
    """Save the learner's topics. An empty list means they skipped the question."""
    if catalog.unknown_tags(db, body.interests):
        error = {"type": "value_error", "loc": ("body", "interests"), "msg": "unknown topic"}
        raise RequestValidationError([error])
    auth.choose_interests(db, current.user, body.interests)
    return _account(current.user, current.session_token)


@router.put("/me/consent")
def choose_consent(body: ConsentRequest, current: Auth, db: Db) -> Account:
    """Allow or refuse the recording of activity. Can be changed at any time."""
    auth.choose_consent(db, current.user, body.allow)
    return _account(current.user, current.session_token)


@router.delete("/me", status_code=204)
def delete_account(body: DeleteAccountRequest, current: Auth, response: Response, db: Db) -> None:
    """The password is asked again: an open session is not enough."""
    user_id = str(current.user.id)
    rate_limit.DELETE_ACCOUNT.hit(user_id)
    try:
        users.delete_account(db, current.user, body.password.get_secret_value())
    except users.WrongPassword:
        raise HTTPException(403, "Wrong password") from None
    except users.LastAdmin:
        raise HTTPException(409, "You are the last admin. Make someone else admin first.") from None
    rate_limit.DELETE_ACCOUNT.clear(user_id)
    _delete_cookie(response)


@router.post("/password-reset/request", status_code=202)
def request_password_reset(body: ResetRequest, request: Request) -> Message:
    rate_limit.RESET_IP.hit(_ip(request))
    rate_limit.RESET_EMAIL.hit(body.email)
    get_queue().enqueue(
        send_password_reset,
        body.email,
        # RQ logs the description, which by default contains the arguments.
        description="password reset email",
        retry=Retry(max=3, interval=[10, 60, 300]),
        result_ttl=0,
        failure_ttl=24 * 3600,
    )
    return Message(message="If an account uses this email, a reset link has been sent")


@router.post("/password-reset/confirm", status_code=204)
def confirm_password_reset(body: ResetConfirmRequest, request: Request, db: Db) -> None:
    rate_limit.RESET_CONFIRM_IP.hit(_ip(request))
    try:
        auth.reset_password(db, body.token.get_secret_value(), body.password.get_secret_value())
    except auth.InvalidResetToken:
        raise HTTPException(400, "This reset link is invalid or has expired") from None

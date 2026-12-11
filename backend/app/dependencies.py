import hmac
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Role, User
from app.services import auth

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

Db = Annotated[Session, Depends(get_db)]


def cookie_name() -> str:
    # The __Host- prefix makes browsers refuse a cookie set by another subdomain.
    return "__Host-session" if get_settings().cookie_secure else "session"


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def check_origin(request: Request) -> None:
    """Refuse changes sent by another website. Applies to every route, even before login."""
    if request.method in SAFE_METHODS:
        return
    origin = request.headers.get("origin")
    if origin is not None:
        allowed = origin in get_settings().allowed_origins
    else:
        allowed = request.headers.get("sec-fetch-site") not in ("cross-site", "same-site")
    if not allowed:
        raise HTTPException(403, "This request comes from another website")


@dataclass(frozen=True)
class CurrentAuth:
    user: User
    session_token: str


def current_auth(request: Request, db: Db) -> CurrentAuth:
    """The logged-in user. Also checks the CSRF token, so no protected route can forget it."""
    token = request.cookies.get(cookie_name())
    user = auth.find_user_by_session(db, token) if token else None
    if token is None or user is None:
        raise HTTPException(401, "Not logged in")
    if request.method not in SAFE_METHODS:
        received = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(received.encode(), auth.csrf_token(token).encode()):
            raise HTTPException(403, "Missing or invalid CSRF token")
    return CurrentAuth(user, token)


Auth = Annotated[CurrentAuth, Depends(current_auth)]


def _require(current: CurrentAuth, *roles: Role) -> CurrentAuth:
    # The role is read from the database at each request, so a change applies at once.
    if current.user.role not in roles:
        raise HTTPException(403, "Your role does not allow this")
    return current


def require_developer(current: Auth) -> CurrentAuth:
    """Admins have all developer rights."""
    return _require(current, Role.DEVELOPER, Role.ADMIN)


def require_admin(current: Auth) -> CurrentAuth:
    return _require(current, Role.ADMIN)


DeveloperAuth = Annotated[CurrentAuth, Depends(require_developer)]
AdminAuth = Annotated[CurrentAuth, Depends(require_admin)]

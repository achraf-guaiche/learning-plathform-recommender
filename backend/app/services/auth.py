import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import PasswordResetToken, Role, User, UserSession
from app.services.mail import send_email
from app.services.passwords import hash_password, needs_rehash, verify_password

SESSION_LIFETIME = timedelta(days=7)
RESET_LIFETIME = timedelta(minutes=30)


class EmailTaken(Exception):
    pass


class InvalidCredentials(Exception):
    pass


class InvalidResetToken(Exception):
    pass


def _new_token() -> str:
    return secrets.token_urlsafe(32)


def _hash_token(token: str) -> str:
    # A fast hash is enough: the token is random, so it cannot be guessed.
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_token(session_token: str) -> str:
    """Derived from the session, so it needs no storage and changes at each login."""
    return hmac.new(session_token.encode(), b"csrf", hashlib.sha256).hexdigest()


def _find_user(db: Session, email: str) -> User | None:
    """Never a simulated learner: no login and no reset link for them."""
    return db.scalar(
        select(User).where(
            func.lower(User.email) == func.lower(email), User.is_simulated.is_(False)
        )
    )


def _start_session(db: Session, user: User) -> str:
    now = datetime.now(UTC)
    db.execute(
        delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= now)
    )
    token = _new_token()
    db.add(
        UserSession(
            user_id=user.id, token_hash=_hash_token(token), expires_at=now + SESSION_LIFETIME
        )
    )
    return token


def register(db: Session, email: str, password: str) -> tuple[User, str]:
    user = User(email=email, password_hash=hash_password(password), role=Role.LEARNER)
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if "uq_users_email_lower" in str(exc.orig):
            raise EmailTaken from None
        raise
    token = _start_session(db, user)
    db.commit()
    return user, token


def log_in(
    db: Session, email: str, password: str, previous_token: str | None = None
) -> tuple[User, str]:
    user = _find_user(db, email)
    correct = verify_password(user.password_hash if user else None, password)
    if user is None or not correct:
        raise InvalidCredentials
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    if previous_token:
        log_out(db, previous_token, commit=False)
    token = _start_session(db, user)
    db.commit()
    return user, token


def find_user_by_session(db: Session, token: str) -> User | None:
    return db.scalar(
        select(User)
        .join(UserSession, UserSession.user_id == User.id)
        .where(
            UserSession.token_hash == _hash_token(token),
            UserSession.expires_at > datetime.now(UTC),
        )
    )


def log_out(db: Session, token: str, *, commit: bool = True) -> None:
    db.execute(delete(UserSession).where(UserSession.token_hash == _hash_token(token)))
    if commit:
        db.commit()


def choose_interests(db: Session, user: User, interests: list[str]) -> None:
    user.interests = interests
    user.onboarded_at = user.onboarded_at or datetime.now(UTC)
    db.commit()


def choose_consent(db: Session, user: User, allow: bool) -> None:
    now = datetime.now(UTC)
    # Allowing twice keeps the first date: that is since when tracking is allowed.
    user.consent_at = (user.consent_at or now) if allow else None
    user.consent_answered_at = now
    db.commit()


def send_reset_link(db: Session, email: str) -> None:
    """Runs in the worker for known and unknown emails alike, so timing reveals nothing."""
    user = _find_user(db, email)
    if user is None:
        return
    now = datetime.now(UTC)
    db.execute(
        delete(PasswordResetToken).where(
            PasswordResetToken.user_id == user.id, PasswordResetToken.expires_at <= now
        )
    )
    token = _new_token()
    db.add(
        PasswordResetToken(
            user_id=user.id, token_hash=_hash_token(token), expires_at=now + RESET_LIFETIME
        )
    )
    db.commit()
    # After "#", the token never reaches a server log or a Referer header.
    link = f"{get_settings().public_url}/reset-password#token={token}"
    send_email(
        user.email,
        "Reset your password",
        f"Open this link to choose a new password:\n\n{link}\n\n"
        f"It works once, for {RESET_LIFETIME.seconds // 60} minutes. "
        "If you did not ask for it, ignore this email.\n",
    )


def reset_password(db: Session, token: str, password: str) -> None:
    # Deleting and reading in one statement: two requests cannot both use the link.
    user_id = db.scalar(
        delete(PasswordResetToken)
        .where(
            PasswordResetToken.token_hash == _hash_token(token),
            PasswordResetToken.expires_at > datetime.now(UTC),
        )
        .returning(PasswordResetToken.user_id)
    )
    if user_id is None:
        db.rollback()
        raise InvalidResetToken
    user = db.get_one(User, user_id)
    user.password_hash = hash_password(password)
    db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user_id))
    db.execute(delete(UserSession).where(UserSession.user_id == user_id))
    db.commit()

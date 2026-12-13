import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Role, User
from app.services import audit
from app.services.catalog import escape_like
from app.services.passwords import verify_password


class UserNotFound(Exception):
    pass


class WrongPassword(Exception):
    pass


class LastAdmin(Exception):
    """Without any admin, nobody could manage the platform."""


class OwnRole(Exception):
    """An admin who gives up the role by mistake cannot take it back."""


class NotAdmin(Exception):
    """The person who asked lost the role in the meantime."""


def find_by_email(db: Session, email: str) -> User:
    user = db.scalar(
        select(User).where(
            func.lower(User.email) == func.lower(email), User.is_simulated.is_(False)
        )
    )
    if user is None:
        raise UserNotFound
    return user


def find_by_id(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None or user.is_simulated:
        raise UserNotFound
    return user


def search(
    db: Session, text: str, role: Role | None, page: int, page_size: int
) -> tuple[list[User], int]:
    """Real accounts by email. Simulated learners are nobody's account."""
    query = select(User).where(User.is_simulated.is_(False))
    if role:
        query = query.where(User.role == role)
    if text:
        query = query.where(
            func.lower(User.email).contains(func.lower(escape_like(text)), escape="\\")
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    ordered = query.order_by(func.lower(User.email))
    return list(db.scalars(ordered.limit(page_size).offset((page - 1) * page_size))), total


def _lock_admins(db: Session) -> Sequence[uuid.UUID]:
    """Locked, so that two simultaneous changes cannot remove the last two admins."""
    return db.scalars(
        select(User.id).where(User.role == Role.ADMIN).order_by(User.id).with_for_update()
    ).all()


def delete_account(db: Session, user: User, password: str) -> None:
    """Sessions, reset links, progress and feedback go with it (ON DELETE CASCADE)."""
    if not verify_password(user.password_hash, password):
        raise WrongPassword
    admins = _lock_admins(db)
    db.refresh(user, with_for_update=True)
    if user.role == Role.ADMIN and len(admins) == 1:
        db.rollback()
        raise LastAdmin
    if user.role != Role.LEARNER:
        # Someone with access to the administration is gone: the others must be able to see it.
        audit.record(
            db,
            actor_id=user.id,
            action="user.deleted",
            target_type="user",
            target_id=user.id,
            details={"role": user.role.value},
        )
    db.delete(user)
    db.commit()


def change_role(db: Session, user: User, role: Role, actor_id: uuid.UUID | None) -> bool:
    """Return False when the user already has this role. Without actor: from the terminal."""
    if actor_id == user.id:
        raise OwnRole
    admins = _lock_admins(db)
    # Read again once it is our turn: another admin may have just removed this one.
    if actor_id is not None and actor_id not in admins:
        db.rollback()
        raise NotAdmin
    db.refresh(user, with_for_update=True)
    previous = user.role
    if previous == role:
        db.rollback()
        return False
    if previous == Role.ADMIN and len(admins) == 1:
        db.rollback()
        raise LastAdmin
    user.role = role
    audit.record(
        db,
        actor_id=actor_id,
        action="user.role_changed",
        target_type="user",
        target_id=user.id,
        details={"from": previous.value, "to": role.value},
    )
    db.commit()
    return True

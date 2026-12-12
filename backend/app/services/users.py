import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Role, User
from app.services import audit
from app.services.passwords import verify_password


class UserNotFound(Exception):
    pass


class WrongPassword(Exception):
    pass


class LastAdmin(Exception):
    """Without any admin, nobody could manage the platform."""


def find_by_email(db: Session, email: str) -> User:
    user = db.scalar(
        select(User).where(
            func.lower(User.email) == func.lower(email), User.is_simulated.is_(False)
        )
    )
    if user is None:
        raise UserNotFound
    return user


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
    """Return False when the user already has this role."""
    admins = _lock_admins(db)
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

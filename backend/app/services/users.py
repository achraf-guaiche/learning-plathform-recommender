import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Role, User
from app.services import audit


class UserNotFound(Exception):
    pass


class LastAdmin(Exception):
    """Without any admin, nobody could manage the platform."""


def find_by_email(db: Session, email: str) -> User:
    user = db.scalar(select(User).where(func.lower(User.email) == func.lower(email)))
    if user is None:
        raise UserNotFound
    return user


def change_role(db: Session, user: User, role: Role, actor_id: uuid.UUID | None) -> bool:
    """Return False when the user already has this role."""
    # Locked, so that two simultaneous changes cannot remove the last two admins.
    admins = db.scalars(
        select(User.id).where(User.role == Role.ADMIN).order_by(User.id).with_for_update()
    ).all()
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

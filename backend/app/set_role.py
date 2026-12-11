"""Change a user's role: python -m app.set_role person@example.com admin"""

import argparse
import sys

from sqlalchemy.orm import Session

from app.database import get_engine
from app.models import Role
from app.services import users


def set_role(db: Session, email: str, role: Role) -> str:
    try:
        changed = users.change_role(db, users.find_by_email(db, email), role, actor_id=None)
    except users.UserNotFound:
        sys.exit("No account uses this email.")
    except users.LastAdmin:
        sys.exit("Refused: this is the last admin. Make someone else admin first.")
    return f"Role changed to {role}." if changed else f"This account is already {role}."


def main() -> None:
    parser = argparse.ArgumentParser(description="Change a user's role.")
    parser.add_argument("email")
    parser.add_argument("role", type=Role, choices=list(Role), metavar="{learner,admin,developer}")
    arguments = parser.parse_args()
    with Session(get_engine()) as db:
        print(set_role(db, arguments.email, arguments.role))


if __name__ == "__main__":
    main()

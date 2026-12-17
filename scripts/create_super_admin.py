"""Creates the first Super Admin, seeding roles if needed.

    python -m scripts.create_super_admin

The password is prompted for and never echoed, logged or accepted as an
argument. For automation, pipe it in with --password-stdin.
"""

import argparse
import getpass
import sys

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.db.model_registry  # noqa: F401
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.modules.roles.model import Role, UserRole
from app.modules.roles.permissions import SUPER_ADMIN
from app.modules.roles.seed import seed_roles
from app.modules.users.model import User


MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128


class BootstrapError(Exception):
    pass


def create_super_admin(db: Session, email: str, full_name: str, password: str) -> User:

    try:
        email = validate_email(email, check_deliverability=False).normalized.lower()
    except EmailNotValidError as error:
        raise BootstrapError(f"Invalid email: {error}") from error

    full_name = full_name.strip()
    if not 1 <= len(full_name) <= 150:
        raise BootstrapError("Full name must be 1 to 150 characters")

    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise BootstrapError(
            f"Password must be {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters"
        )

    seed_roles(db)
    role = db.scalar(select(Role).where(Role.code == SUPER_ADMIN))

    if db.scalar(select(UserRole.user_id).where(UserRole.role_id == role.id).limit(1)):
        raise BootstrapError("A Super Admin already exists; nothing was changed")

    if db.scalar(select(User.id).where(User.email == email)):
        raise BootstrapError("A user with this email already exists; nothing was changed")

    user = User(full_name=full_name, email=email, password_hash=hash_password(password))
    db.add(user)
    db.flush()
    db.add(UserRole(user_id=user.id, role_id=role.id))
    db.commit()
    return user


def read_password(from_stdin: bool) -> str:

    if from_stdin:
        return sys.stdin.readline().rstrip("\r\n")

    password = getpass.getpass("Password: ")
    if getpass.getpass("Confirm password: ") != password:
        raise BootstrapError("Passwords do not match")
    return password


def main() -> int:

    parser = argparse.ArgumentParser(description="Create the first Super Admin")
    parser.add_argument("--email")
    parser.add_argument("--name")
    parser.add_argument("--password-stdin", action="store_true")
    args = parser.parse_args()

    if args.password_stdin and not (args.email and args.name):
        parser.error("--password-stdin requires --email and --name")

    try:
        email = args.email or input("Email: ")
        full_name = args.name or input("Full name: ")
        password = read_password(args.password_stdin)
        with SessionLocal() as db:
            user = create_super_admin(db, email, full_name, password)
    except BootstrapError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    print(f"Super Admin created (id {user.id})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

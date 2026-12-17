"""Adds the initial admin roles and permissions. Safe to run repeatedly.

    python -m scripts.seed_roles
"""

import app.db.model_registry  # noqa: F401
from app.db.session import SessionLocal
from app.modules.roles.seed import seed_roles


def main() -> None:
    with SessionLocal() as db:
        added = seed_roles(db)
        db.commit()
    print("Added: " + ", ".join(f"{count} {kind}" for kind, count in added.items()))


if __name__ == "__main__":
    main()

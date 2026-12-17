from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.roles.model import Permission, Role, RolePermission
from app.modules.roles.permissions import PERMISSION_NAMES, ROLE_DEFINITIONS


def seed_roles(db: Session) -> dict[str, int]:
    """Adds any missing roles, permissions and grants. Safe to run repeatedly.

    It never deletes or renames, so other modules' roles are untouched.
    The caller commits. Returns how many rows of each kind were added.
    """

    added = {"permissions": 0, "roles": 0, "grants": 0}

    permissions = {p.code: p for p in db.scalars(select(Permission))}
    for code, name in PERMISSION_NAMES.items():
        if code not in permissions:
            permissions[code] = Permission(code=code.value, name=name)
            db.add(permissions[code])
            added["permissions"] += 1

    roles = {r.code: r for r in db.scalars(select(Role))}
    for code, (name, description, _) in ROLE_DEFINITIONS.items():
        if code not in roles:
            roles[code] = Role(code=code, name=name, description=description)
            db.add(roles[code])
            added["roles"] += 1

    db.flush()

    grants = {(row.role_id, row.permission_id) for row in db.scalars(select(RolePermission))}
    for role_code, (_, _, codes) in ROLE_DEFINITIONS.items():
        for code in codes:
            key = (roles[role_code].id, permissions[code].id)
            if key not in grants:
                db.add(RolePermission(role_id=key[0], permission_id=key[1]))
                added["grants"] += 1

    db.flush()
    return added

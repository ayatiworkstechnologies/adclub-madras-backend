import pytest
from alembic import command
from sqlalchemy import func, inspect, select

from app.db.session import engine
from app.modules.users.model import User
from scripts.create_super_admin import BootstrapError, create_super_admin


STRONG = "a-long-unique-passphrase"


def test_bootstrapped_admin_can_log_in(db, login):
    create_super_admin(db, "Owner@Example.com", "Owner", STRONG)
    response = login(email="owner@example.com", password=STRONG)
    assert response.status_code == 200
    assert response.json()["roles"] == ["super_admin"]


def test_second_super_admin_is_refused(db):
    create_super_admin(db, "owner@example.com", "Owner", STRONG)
    with pytest.raises(BootstrapError, match="already exists"):
        create_super_admin(db, "other@example.com", "Other", STRONG)
    db.rollback()
    assert db.scalar(select(func.count()).select_from(User)) == 1


def test_existing_user_is_never_promoted(db, make_user):
    make_user(email="owner@example.com")
    with pytest.raises(BootstrapError, match="email already exists"):
        create_super_admin(db, "owner@example.com", "Owner", STRONG)


@pytest.mark.parametrize(
    ("email", "name", "password"),
    [("not-an-email", "Owner", STRONG), ("o@example.com", " ", STRONG), ("o@example.com", "Owner", "short")],
)
def test_bad_input_is_refused(db, email, name, password):
    with pytest.raises(BootstrapError):
        create_super_admin(db, email, name, password)


def test_migration_is_reversible_and_matches_models(database):
    command.downgrade(database, "d21bd67b6341")
    tables = set(inspect(engine).get_table_names())
    assert "users" in tables and "user_sessions" not in tables
    command.upgrade(database, "head")
    command.check(database)

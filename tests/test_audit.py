"""The activity log: what it shows, its filters, and that nobody can change it."""

import re
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import delete, select, update

from app.modules.audit import reader
from app.modules.audit.model import AuditLog, AuditLogIsPermanent
from app.modules.auth.service import utc_now


LOGS = "/api/v1/admin/audit-logs"
CAREERS = "/api/v1/admin/content/pages/careers"


@pytest.fixture
def entries(db, make_user, login, client):
    admin = make_user("admin", email="admin@example.com")
    admin.full_name = "Asha Admin"
    target = make_user("editor", email="target@example.com")
    target.full_name = "Tara Target"
    db.commit()
    login("admin@example.com")
    client.post(f"{CAREERS}/collections/listings/records", json={"data": {"title": "Art Director"}})
    client.put(f"{CAREERS}/sections/jobs", json={"version": 0, "data": {"title": "Latest"}})
    rows = [
        ("media.uploaded", "media", 5, {"title": "Logo", "original_name": "secret-name.png"}, None),
        ("enquiry.updated", "enquiry", 7, {"status": ["new", "closed"], "email": "person@example.com"}, admin.id),
        ("user.updated", "user", target.id, {"role": ["editor", "admin"], "fields": ["email"], "password": "hunter2"}, admin.id),
        ("future.thing", "future", 1, {"token": "t0ken"}, admin.id),
    ]
    for action, kind, entity, changes, user in rows:
        db.add(AuditLog(user_id=user, action=action, entity_type=kind, entity_id=entity, changes=changes, created_at=utc_now() - timedelta(days=40 if kind == "media" else 0)))
        db.flush()
    db.commit()
    return admin


def found(client, **query) -> list[str]:
    answer = client.get(LOGS, params=query)
    assert answer.status_code == 200
    assert answer.json()["total"] == len(answer.json()["items"])
    return [item["action"] for item in answer.json()["items"]]


def test_entries_are_told_in_words_without_personal_data(client, entries):
    answer = client.get(LOGS)
    items = {item["action"]: item for item in answer.json()["items"]}
    assert [(i["module"], i["detail"]) for i in answer.json()["items"]] == [
        ("CMS", ""), ("Users & Roles", "Tara Target. Role changed from Editor to Admin. Email changed"),
        ("Enquiries", "Enquiry 7, new to closed"), ("Media Library", "Logo"), ("Careers", "Latest Jobs"), ("Careers", "Art Director"),
    ]
    assert items["Uploaded a file"]["administrator"] is None and items["Saved a draft"]["administrator"] == "Asha Admin"
    assert set(items["Saved a draft"]) == {"id", "created_at", "administrator", "action", "module", "detail"}
    for secret in ("hunter2", "t0ken", "@", "secret-name"):
        assert secret not in answer.text


def test_search_and_filters(client, entries):
    assert found(client, module="page:careers") == ["Saved a draft"] * 2
    assert found(client, module="page:homepage") == []
    assert found(client, module="user") == found(client, action="user.updated") == ["Edited an account"]
    assert len(found(client, administrator=entries.id)) == 5
    assert len(found(client, days=30)) == 5 and len(found(client, days=1)) == 5
    assert found(client, search="LOGO") == ["Uploaded a file"]
    assert len(found(client, search="asha")) == 5 and len(found(client, search="careers")) == 2
    assert found(client, search="edited an") == ["Edited an account"] and found(client, search="%") == []
    page = client.get(LOGS, params={"page": 2, "page_size": 4}).json()
    assert page["total"] == 6 and len(page["items"]) == 2
    choices = client.get(f"{LOGS}/filters").json()
    assert choices["administrators"] == [{"value": str(entries.id), "label": "Asha Admin"}]
    assert {"value": "page:careers", "label": "Careers"} in choices["modules"]


def test_nothing_can_change_the_log(client, db, entries):
    for method in ("post", "put", "patch", "delete"):
        assert getattr(client, method)(LOGS).status_code == 405
        assert getattr(client, method)(f"{LOGS}/1").status_code == 404
    entry = db.scalar(select(AuditLog).limit(1))
    entry.action = "x"
    with pytest.raises(AuditLogIsPermanent):
        db.flush()
    db.rollback()
    db.delete(db.scalar(select(AuditLog).limit(1)))
    with pytest.raises(AuditLogIsPermanent):
        db.flush()
    db.rollback()
    for statement in (delete(AuditLog), update(AuditLog).values(action="x")):
        with pytest.raises(AuditLogIsPermanent):
            db.execute(statement)
        db.rollback()
    assert len(db.scalars(select(AuditLog)).all()) == 6


def test_every_recorded_action_has_words():
    code = "".join(p.read_text(encoding="utf8") for p in Path("app").rglob("*.py") if p.name != "reader.py")
    written = set(re.findall(r'"((?:media|enquiry|job|user|meta)\.[a-z_]+)"', code))
    written = {a for a in written if a.split(".")[1] not in ("view", "upload", "delete", "manage")}
    written |= {f"content.{a}" for a in re.findall(r'_log(?:_order)?\(db, identity, "([a-z_]+)"', code)}
    assert written == set(reader.ACTIONS)

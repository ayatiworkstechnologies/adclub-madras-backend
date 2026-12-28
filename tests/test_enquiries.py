from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core.config import settings
from app.modules.audit.model import AuditLog
from app.modules.auth.service import utc_now
from app.modules.enquiries.model import Enquiry


SUBMIT = "/api/v1/enquiries/pgda"
ADMIN = "/api/v1/admin/enquiries"
PERSON = {
    "name": "Meena Rajan", "mobile": "+91 98400 12345", "email": "Meena@Example.com",
    "profile": "Working professional", "seconds": 14.2,
}


def send(client, **changes):
    return client.post(SUBMIT, json={**PERSON, **changes})


def rows(db) -> list[Enquiry]:
    db.rollback()
    db.expire_all()
    return list(db.scalars(select(Enquiry).order_by(Enquiry.id)))


@pytest.fixture
def signed_in(make_user, login):
    def sign_in(role):
        make_user(role, email=f"{role}@example.com")
        assert login(f"{role}@example.com").status_code == 200

    return sign_in


# --- Sending ---------------------------------------------------------------

def test_enquiry_is_stored(client, db):
    answer = send(client, name="  Meena \n Rajan ")
    assert answer.status_code == 201 and answer.json() == {"received": True}
    assert answer.headers["cache-control"] == "no-store"
    [row] = rows(db)
    assert (row.name, row.mobile, row.email) == ("Meena Rajan", "+919840012345", "meena@example.com")
    assert (row.source, row.status, row.profile) == ("pgda", "new", "Working professional")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", ""), ("name", "x"), ("name", "12345"), ("name", "a" * 81), ("name", "Win https://spam.example"),
        ("name", "<script>alert(1)</script>"), ("mobile", ""), ("mobile", "12345"), ("mobile", "98400 1234x"),
        ("mobile", "+0123456789"), ("mobile", "٩٨٤٠٠١٢٣٤٥"), ("email", "nobody"), ("email", "a@b"), ("email", "a@example.com\nBcc: b@example.com"),
        ("profile", ""), ("profile", "p" * 61), ("seconds", -1), ("status", "closed"), ("note", "x"),
    ],
)
def test_bad_enquiries_are_refused(client, db, field, value):
    answer = send(client, **{field: value})
    assert answer.status_code == 422
    assert answer.json()["detail"][0]["loc"][-1] == field
    assert rows(db) == []


@pytest.mark.parametrize("mobile", ["9840012345", "098400-12345", "(044) 2814 1234", "+44 20 7946 0958"])
def test_phone_formats(client, mobile):
    assert send(client, mobile=mobile).status_code == 201


@pytest.mark.parametrize("sign", [{"website": "https://x.example"}, {"seconds": 0.4}])
def test_robots_are_kept_apart(client, db, signed_in, sign):
    answer = send(client, **sign)
    assert answer.status_code == 201 and answer.json() == {"received": True}  # nothing to learn from
    assert [row.status for row in rows(db)] == ["spam"]
    signed_in("admin")
    assert client.get(ADMIN).json()["items"] == []
    assert client.get(ADMIN, params={"status": "spam"}).json()["total"] == 1


def test_sent_twice_is_stored_once(client, db):
    assert [send(client).status_code for _ in range(5)] == [201] * 5
    assert len(rows(db)) == 1


def test_limit_per_person(client, db):
    profiles = ["a", "b", "c", "d"]
    assert [send(client, profile=p).status_code for p in profiles] == [201, 201, 201, 429]
    # The same number with another email address is the same person.
    assert send(client, email="other@example.com").status_code == 429
    assert len(rows(db)) == 3
    db.execute(update(Enquiry).values(created_at=utc_now() - timedelta(hours=25)))
    db.commit()
    assert send(client, profile="d").status_code == 201


def test_limit_per_address(client, db, monkeypatch):
    monkeypatch.setattr(settings, "ENQUIRY_MAX_PER_IP_PER_HOUR", 2)
    answers = [send(client, email=f"p{i}@example.com", mobile=f"984001234{i}").status_code for i in range(3)]
    assert answers == [201, 201, 429]


def test_addresses_are_forgotten(client, db):
    send(client)
    [row] = rows(db)
    assert row.ip_address
    row.created_at = utc_now() - timedelta(hours=2)
    db.commit()
    send(client, email="other@example.com", mobile="9840099999")
    assert [row.ip_address is None for row in rows(db)] == [True, False]


def test_other_sites_cannot_send(client, db):
    answer = client.post(SUBMIT, json=PERSON, headers={"Origin": "https://evil.example"})
    assert answer.status_code == 403 and rows(db) == []


def test_enquiries_cannot_be_read_publicly(client):
    send(client)
    assert client.get(SUBMIT).status_code == 405
    assert client.get(ADMIN).status_code == 401


# --- Managing --------------------------------------------------------------

@pytest.mark.parametrize(
    ("role", "view", "manage"), [("editor", 403, 403), ("publisher", 200, 403), ("admin", 200, 200), ("super_admin", 200, 200)]
)
def test_roles(client, db, signed_in, role, view, manage):
    send(client)
    [row] = rows(db)
    url = f"{ADMIN}/{row.id}"
    signed_in(role)
    listed = client.get(ADMIN)
    assert listed.status_code == view
    if view == 200:
        assert listed.headers["cache-control"] == "no-store"
        assert "ip_address" not in listed.json()["items"][0]
    assert client.patch(url, json={"status": "contacted"}).status_code == manage
    assert client.delete(url).status_code == (204 if manage == 200 else 403)
    assert len(rows(db)) == (0 if manage == 200 else 1)


def test_list(client, db, signed_in):
    for i, name in enumerate(["Asha", "Bala", "Chitra"]):
        send(client, name=name, email=f"{name}@example.com", mobile=f"984001234{i}")
    signed_in("admin")

    def names(**params):
        return [item["name"] for item in client.get(ADMIN, params=params).json()["items"]]

    assert names() == ["Chitra", "Bala", "Asha"]  # newest first
    assert names(page_size=2, page=2) == ["Asha"]
    assert names(search="bala@") == ["Bala"]
    assert names(search="98400 12342") == ["Chitra"]
    # The digits of an email address do not match phone numbers.
    assert names(search="bala2@example.com") == []
    assert names(search="%") == []
    assert names(status="contacted") == []
    assert client.get(ADMIN).json()["new"] == 3
    assert client.get(ADMIN, params={"status": "nonsense"}).status_code == 422


def test_handling_is_recorded_without_personal_details(client, db, signed_in):
    send(client)
    [row] = rows(db)
    url = f"{ADMIN}/{row.id}"
    signed_in("admin")

    changed = client.patch(url, json={"status": "contacted", "note": " Called,\r\nwill visit. "}).json()
    assert (changed["status"], changed["note"], changed["handled_by"]) == ("contacted", "Called,\nwill visit.", "Test User")
    # Only what is sent changes, and no change means no entry.
    assert client.patch(url, json={"status": "closed"}).json()["note"] == "Called,\nwill visit."
    assert client.patch(url, json={"status": "closed"}).status_code == 200
    assert client.patch(url, json={"name": "Other"}).status_code == 422
    assert client.delete(url).status_code == 204
    assert client.patch(url, json={"status": "new"}).status_code == 404

    log = [(e.action, e.changes) for e in db.scalars(select(AuditLog).where(AuditLog.entity_type == "enquiry").order_by(AuditLog.id))]
    assert log == [
        ("enquiry.updated", {"status": ["new", "contacted"], "note": "changed"}),
        ("enquiry.updated", {"status": ["contacted", "closed"]}),
        ("enquiry.deleted", {"source": "pgda", "status": "closed"}),
    ]

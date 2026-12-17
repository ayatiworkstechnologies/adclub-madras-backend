import pytest
from sqlalchemy import select

from app.core.config import settings
from app.modules.audit.model import AuditLog
from app.modules.enquiries import notify
from app.modules.enquiries.model import Enquiry
from tests.test_enquiries import PERSON as PGDA_PERSON


SUBMIT = "/api/v1/enquiries/contact"
ADMIN = "/api/v1/admin/enquiries"
PERSON = {
    "name": "Ravi Kumar", "company": "Kumar & Co", "email": "Ravi@Example.com", "phone": "044 4269 4778",
    "message": "We would like to sponsor the next event.\r\n\r\n\r\nPlease call.", "seconds": 20,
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


@pytest.fixture
def mailbox(monkeypatch):
    sent = []

    class FakeSmtp:
        def __init__(self, host, port, timeout):
            sent.append({"host": host, "port": port})

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self):
            sent[-1]["tls"] = True

        def login(self, user, password):
            sent[-1]["login"] = (user, password)

        def send_message(self, message):
            sent[-1]["message"] = message

    monkeypatch.setattr(notify.smtplib, "SMTP", FakeSmtp)
    return sent


def test_message_is_stored(client, db, mailbox):
    answer = send(client, company="  Kumar   & Co ")
    assert answer.status_code == 201 and answer.json() == {"received": True}
    assert answer.headers["cache-control"] == "no-store"
    [row] = rows(db)
    assert (row.source, row.status, row.profile) == ("contact", "new", "")
    assert (row.name, row.company, row.email, row.mobile) == ("Ravi Kumar", "Kumar & Co", "ravi@example.com", "04442694778")
    assert row.message == "We would like to sponsor the next event.\n\nPlease call."
    assert mailbox == []  # mail is not set up


def test_company_is_optional(client, db):
    payload = {key: value for key, value in PERSON.items() if key != "company"}
    assert client.post(SUBMIT, json=payload).status_code == 201
    assert rows(db)[0].company == ""


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", ""), ("name", "x"), ("name", "Buy at www.spam.example"), ("company", "c" * 121),
        ("company", "visit https://spam.example"), ("email", "nobody"), ("email", "a@example.com\nBcc: b@example.com"),
        ("phone", ""), ("phone", "12345"), ("phone", "98400 1234x"), ("message", ""), ("message", "Too short"),
        ("message", "m" * 2001), ("message", "Hello <a href='x'>click</a> here"),
        ("message", "See http://a.example http://b.example http://c.example"), ("seconds", -1), ("profile", "x"),
        ("status", "closed"),
    ],
)
def test_bad_messages_are_refused(client, db, field, value):
    answer = send(client, **{field: value})
    assert answer.status_code == 422
    assert answer.json()["detail"][0]["loc"][-1] == field
    assert rows(db) == []


@pytest.mark.parametrize("sign", [{"website": "https://x.example"}, {"seconds": 0.5}])
def test_robots_are_kept_apart(client, db, mailbox, monkeypatch, sign):
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.org")
    monkeypatch.setattr(settings, "SMTP_FROM", "website@example.org")
    monkeypatch.setattr(settings, "ENQUIRY_NOTIFY_EMAILS", "office@example.org")
    assert send(client, **sign).json() == {"received": True}
    assert [row.status for row in rows(db)] == ["spam"]
    assert mailbox == []  # nobody is told about spam


def test_sent_twice_is_stored_once(client, db):
    assert [send(client).status_code for _ in range(3)] == [201] * 3
    assert len(rows(db)) == 1


def test_limit_per_person_counts_every_form(client, db):
    assert client.post("/api/v1/enquiries/pgda", json={**PGDA_PERSON, "email": PERSON["email"]}).status_code == 201
    answers = [send(client, message=f"Question number {i} about events.").status_code for i in range(3)]
    assert answers == [201, 201, 429]
    assert len(rows(db)) == 3


def test_limit_per_address(client, db, monkeypatch):
    monkeypatch.setattr(settings, "ENQUIRY_MAX_PER_IP_PER_HOUR", 1)
    assert send(client).status_code == 201
    assert send(client, email="other@example.com", phone="9840099999").status_code == 429


def test_other_sites_cannot_send(client, db):
    assert client.post(SUBMIT, json=PERSON, headers={"Origin": "https://evil.example"}).status_code == 403
    assert rows(db) == []


def test_staff_are_told_without_personal_details(client, db, mailbox, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.org")
    monkeypatch.setattr(settings, "SMTP_PORT", 2525)
    monkeypatch.setattr(settings, "SMTP_FROM", "website@example.org")
    monkeypatch.setattr(settings, "SMTP_USERNAME", "website")
    monkeypatch.setattr(settings, "ENQUIRY_NOTIFY_EMAILS", "office@example.org, head@example.org")
    assert send(client).status_code == 201
    [mail] = mailbox
    assert (mail["host"], mail["port"], mail["tls"], mail["login"][0]) == ("smtp.example.org", 2525, True, "website")
    message = mail["message"]
    assert message["To"] == "office@example.org, head@example.org"
    text = message.as_string()
    for detail in ("Ravi", "ravi@example.com", "4269", "sponsor", "Kumar"):
        assert detail not in text


def test_a_mail_failure_does_not_lose_the_message(client, db, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.org")
    monkeypatch.setattr(settings, "SMTP_FROM", "website@example.org")
    monkeypatch.setattr(settings, "ENQUIRY_NOTIFY_EMAILS", "office@example.org")

    def refuse(*args, **kwargs):
        raise OSError("connection refused")

    monkeypatch.setattr(notify.smtplib, "SMTP", refuse)
    assert send(client).status_code == 201
    assert len(rows(db)) == 1


def test_staff_filter_by_form(client, db, signed_in):
    client.post("/api/v1/enquiries/pgda", json=PGDA_PERSON)
    send(client)
    signed_in("publisher")

    def names(**params):
        answer = client.get(ADMIN, params=params)
        assert answer.status_code == 200
        return [(item["source"], item["name"]) for item in answer.json()["items"]]

    assert names() == [("contact", "Ravi Kumar"), ("pgda", "Meena Rajan")]
    assert names(source="contact") == [("contact", "Ravi Kumar")]
    assert names(source="pgda") == [("pgda", "Meena Rajan")]
    assert names(search="sponsor") == [("contact", "Ravi Kumar")]
    assert names(search="Kumar & Co") == [("contact", "Ravi Kumar")]
    assert client.get(ADMIN, params={"source": "nonsense"}).status_code == 422
    item = client.get(ADMIN, params={"source": "contact"}).json()["items"][0]
    assert item["company"] == "Kumar & Co" and item["message"].startswith("We would like")
    assert "ip_address" not in item


@pytest.mark.parametrize(("role", "view", "manage"), [("editor", 403, 403), ("publisher", 200, 403), ("admin", 200, 200)])
def test_roles(client, db, signed_in, role, view, manage):
    send(client)
    [row] = rows(db)
    signed_in(role)
    assert client.get(ADMIN, params={"source": "contact"}).status_code == view
    assert client.patch(f"{ADMIN}/{row.id}", json={"status": "contacted"}).status_code == manage
    if manage == 200:
        logged = db.scalars(select(AuditLog).where(AuditLog.action == "enquiry.updated")).all()
        assert logged and "Ravi" not in str(logged[-1].changes)

"""PGDA campaign tracking, lead management and campaign reports."""

import csv
import io
import re
import zipfile
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.modules.audit.model import AuditLog
from app.modules.enquiries.model import Enquiry, EnquiryNote
from tests.test_contact_enquiries import PERSON as CONTACT
from tests.test_enquiries import PERSON
from tests.test_job_submissions import send as send_job


pytestmark = pytest.mark.usefixtures("media_root")

SUBMIT = "/api/v1/enquiries/pgda"
PGDA = "/api/v1/admin/pgda"
GOOGLE = {"utm_source": "google", "utm_medium": "cpc", "utm_campaign": "pgda-2026", "utm_content": "banner-a", "utm_term": "advertising course"}


def send(client, n=0, **changes):
    """A PGDA enquiry from a different person each time."""
    person = {**PERSON, "email": f"lead{n}@example.com", "mobile": f"98400{n:05d}", "name": f"Lead Number {chr(65 + n)}"}
    return client.post(SUBMIT, json={**person, **changes})


def rows(db) -> list[Enquiry]:
    db.rollback()
    db.expire_all()
    return list(db.scalars(select(Enquiry).order_by(Enquiry.id)))


def received(db, enquiry_id: int, when: datetime) -> None:
    db.execute(update(Enquiry).where(Enquiry.id == enquiry_id).values(created_at=when))
    db.commit()


def audit(db, action: str) -> list[AuditLog]:
    db.rollback()
    return list(db.scalars(select(AuditLog).where(AuditLog.action == action)))


@pytest.fixture
def signed_in(make_user, login):
    def sign_in(role, email=None):
        user = make_user(role, email=email or f"{role}@example.com")
        assert login(user.email).status_code == 200
        return user

    return sign_in


# --- Campaign tracking -------------------------------------------------------------------

def test_a_campaign_enquiry_keeps_its_utm_values(client, db):
    assert send(client, **GOOGLE).status_code == 201
    [row] = rows(db)
    assert (row.utm_source, row.utm_medium, row.utm_campaign, row.utm_content, row.utm_term) == tuple(GOOGLE.values())
    assert (row.source, row.status, row.lead_status, row.assigned_to, row.follow_up_on) == ("pgda", "new", "new", None, None)


def test_an_ordinary_enquiry_is_direct(client, db):
    assert send(client).status_code == 201
    [row] = rows(db)
    assert [getattr(row, f"utm_{n}") for n in ("source", "medium", "campaign", "content", "term")] == [""] * 5
    assert row.lead_status == "new"


def test_odd_campaign_values_are_cleaned_never_refused(client, db):
    answer = send(client, utm_source="  Face\nbook <script> ", utm_medium=42, utm_campaign="x" * 500, utm_term=None)
    assert answer.status_code == 201
    [row] = rows(db)
    assert (row.utm_source, row.utm_medium, row.utm_term) == ("Face book script", "", "")
    assert row.utm_campaign == "x" * 100


def test_other_campaign_fields_are_still_refused(client, db):
    assert send(client, utm_id="123").status_code == 422
    assert rows(db) == []


def test_the_same_enquiry_from_two_campaigns_is_still_one(client, db):
    assert send(client, **GOOGLE).status_code == 201
    assert send(client, utm_source="facebook").status_code == 201
    assert len(rows(db)) == 1


def test_contact_and_careers_are_not_leads(client, db):
    assert client.post("/api/v1/enquiries/contact", json=CONTACT).status_code == 201
    assert send_job(client).status_code == 201
    for row in rows(db):
        assert (row.lead_status, row.utm_source, row.utm_campaign) == (None, "", "")


# --- The leads list ----------------------------------------------------------------------

def test_leads_list_only_pgda_without_spam(client, db, signed_in):
    send(client, 0, **GOOGLE)
    send(client, 1, seconds=0.5)  # a robot: spam
    client.post("/api/v1/enquiries/contact", json=CONTACT)
    signed_in("admin")
    page = client.get(f"{PGDA}/leads").json()
    assert page["total"] == 1
    [lead] = page["items"]
    assert lead["campaign"] == {"source": "google", "medium": "cpc", "campaign": "pgda-2026", "content": "banner-a", "term": "advertising course"}
    assert (lead["lead_status"], lead["assigned_to"], lead["notes"]) == ("new", None, 0)


def test_leads_are_filtered_and_paged(client, db, signed_in):
    send(client, 0, **GOOGLE)
    send(client, 1, utm_source="facebook", utm_campaign="pgda-2026")
    send(client, 2)
    signed_in("admin")

    def names(**params):
        return sorted(i["name"] for i in client.get(f"{PGDA}/leads", params=params).json()["items"])

    assert names(source="google") == ["Lead Number A"]
    assert names(source="__none__") == ["Lead Number C"]
    assert names(campaign="pgda-2026") == ["Lead Number A", "Lead Number B"]
    assert names(campaign="__none__") == ["Lead Number C"]
    assert names(search="advertising course") == ["Lead Number A"]
    assert names(search="98400 00001") == ["Lead Number B"]
    first = client.get(f"{PGDA}/leads", params={"page_size": 2}).json()
    second = client.get(f"{PGDA}/leads", params={"page_size": 2, "page": 2}).json()
    assert (first["total"], len(first["items"]), len(second["items"])) == (3, 2, 1)


def test_dates_are_days_in_india(client, db, signed_in):
    send(client, 0)
    send(client, 1)
    a, b = rows(db)
    # 23 Dec 00:10 IST is still 22 Dec in UTC.
    received(db, a.id, datetime(2026, 12, 22, 18, 40))
    received(db, b.id, datetime(2026, 12, 22, 18, 20))  # 22 Dec 23:50 IST
    signed_in("admin")

    def found(**params):
        return [i["id"] for i in client.get(f"{PGDA}/leads", params=params).json()["items"]]

    assert found(date_from="2026-12-23") == [a.id]
    assert found(date_to="2026-12-22") == [b.id]
    assert found(date_from="2026-12-22", date_to="2026-12-23") == [a.id, b.id]


def test_reading_needs_enquiries_view_and_changing_needs_manage(client, db, signed_in):
    send(client)
    [row] = rows(db)
    signed_in("editor")
    assert client.get(f"{PGDA}/leads").status_code == 403
    assert client.get(f"{PGDA}/reports").status_code == 403
    client.cookies.clear()
    signed_in("publisher")
    assert client.get(f"{PGDA}/leads").status_code == 200
    assert client.get(f"{PGDA}/reports").status_code == 200
    assert client.patch(f"{PGDA}/leads/{row.id}", json={"lead_status": "contacted"}).status_code == 403
    assert client.post(f"{PGDA}/leads/{row.id}/notes", json={"body": "Called"}).status_code == 403
    assert client.get(f"{PGDA}/leads/export").status_code == 403
    assert client.get(f"{PGDA}/reports/export").status_code == 200  # counts only


def test_a_contact_enquiry_is_not_a_lead(client, db, signed_in):
    client.post("/api/v1/enquiries/contact", json=CONTACT)
    [row] = rows(db)
    signed_in("admin")
    assert client.get(f"{PGDA}/leads/{row.id}").status_code == 404
    assert client.patch(f"{PGDA}/leads/{row.id}", json={"lead_status": "enrolled"}).status_code == 404


# --- Handling a lead ---------------------------------------------------------------------

def test_status_assignment_and_follow_up(client, db, signed_in, make_user):
    send(client)
    [row] = rows(db)
    admin = signed_in("admin")
    colleague = make_user("publisher", email="colleague@example.com")
    staff = client.get(f"{PGDA}/staff").json()
    assert {s["id"] for s in staff} == {admin.id, colleague.id}

    answer = client.patch(f"{PGDA}/leads/{row.id}", json={"lead_status": "follow_up", "assigned_to": colleague.id, "follow_up_on": "2026-12-30"})
    assert answer.status_code == 200
    lead = answer.json()
    assert (lead["lead_status"], lead["assigned_to"]["id"], lead["follow_up_on"], lead["handled_by"]) == ("follow_up", colleague.id, "2026-12-30", "Test User")
    # Acted on: no longer waiting in the Enquiries inbox
    assert lead["status"] == "contacted"
    [logged] = audit(db, "enquiry.lead_updated")
    assert logged.changes["lead_status"] == ["new", "follow_up"] and logged.changes["status"] == ["new", "contacted"]

    cleared = client.patch(f"{PGDA}/leads/{row.id}", json={"assigned_to": None, "follow_up_on": None}).json()
    assert (cleared["assigned_to"], cleared["follow_up_on"], cleared["lead_status"]) == (None, None, "follow_up")
    assert client.get(f"{PGDA}/leads", params={"assigned": "__none__"}).json()["total"] == 1


def test_only_staff_who_see_enquiries_can_be_assigned(client, db, signed_in, make_user):
    send(client)
    [row] = rows(db)
    signed_in("admin")
    editor = make_user("editor", email="editor@example.com")
    gone = make_user("admin", email="gone@example.com", active=False)
    for user in (editor, gone):
        assert client.patch(f"{PGDA}/leads/{row.id}", json={"assigned_to": user.id}).status_code == 422
    assert client.patch(f"{PGDA}/leads/{row.id}", json={"lead_status": "won"}).status_code == 422


def test_follow_up_notes(client, db, signed_in):
    send(client)
    [row] = rows(db)
    signed_in("admin")
    assert client.post(f"{PGDA}/leads/{row.id}/notes", json={"body": "  "}).status_code == 422
    assert client.post(f"{PGDA}/leads/{row.id}/notes", json={"body": "Called, will visit on Monday."}).status_code == 201
    lead = client.post(f"{PGDA}/leads/{row.id}/notes", json={"body": "Visited the campus."}).json()
    assert [n["body"] for n in lead["history"]] == ["Visited the campus.", "Called, will visit on Monday."]
    assert lead["history"][0]["author"] == "Test User" and lead["notes"] == 2
    assert client.get(f"{PGDA}/leads").json()["items"][0]["notes"] == 2
    # The audit log says a note was added, never what it said.
    assert [a.changes for a in audit(db, "enquiry.note_added")] == [{"note": "added"}, {"note": "added"}]

    assert client.delete(f"/api/v1/admin/enquiries/{row.id}").status_code == 204
    db.rollback()
    assert db.scalars(select(EnquiryNote)).all() == []


# --- Exports -----------------------------------------------------------------------------

def test_leads_export_as_csv(client, db, signed_in):
    send(client, 0, **GOOGLE)
    send(client, 1, utm_campaign="=HYPERLINK(\"http://evil.example\")")
    signed_in("admin")
    answer = client.get(f"{PGDA}/leads/export", params={"format": "csv"})
    assert answer.status_code == 200 and answer.headers["content-type"].startswith("text/csv")
    assert re.fullmatch(r'attachment; filename="pgda-leads-\d{4}-\d{2}-\d{2}\.csv"', answer.headers["content-disposition"])
    assert answer.content.startswith("\ufeff".encode())
    table = list(csv.reader(io.StringIO(answer.content.decode("utf-8-sig"))))
    assert table[0][:3] == ["Reference", "Received (IST)", "Name"]
    by_name = {r[2]: dict(zip(table[0], r, strict=True)) for r in table[1:]}
    assert by_name["Lead Number A"]["Source"] == "google" and by_name["Lead Number A"]["Campaign"] == "pgda-2026"
    assert by_name["Lead Number B"]["Source"] == "Direct / Unattributed"
    # A value typed on the public form can never run as a formula.
    assert by_name["Lead Number B"]["Campaign"].startswith("'=")
    [logged] = audit(db, "enquiry.leads_exported")
    assert logged.changes["rows"] == 2 and logged.changes["format"] == "csv"


def test_leads_export_as_excel_follows_the_filters(client, db, signed_in):
    send(client, 0, **GOOGLE)
    send(client, 1)
    signed_in("admin")
    answer = client.get(f"{PGDA}/leads/export", params={"format": "xlsx", "source": "google"})
    assert answer.status_code == 200 and "spreadsheetml" in answer.headers["content-type"]
    book = zipfile.ZipFile(io.BytesIO(answer.content))
    assert book.testzip() is None
    sheet = book.read("xl/worksheets/sheet1.xml").decode()
    assert "Lead Number A" in sheet and "Lead Number B" not in sheet
    assert '<sheet name="PGDA leads"' in book.read("xl/workbook.xml").decode()
    assert audit(db, "enquiry.leads_exported")[0].changes["filters"] == {"source": "google"}


# --- Campaign reports --------------------------------------------------------------------

def report(client, **params):
    answer = client.get(f"{PGDA}/reports", params=params)
    assert answer.status_code == 200, answer.text
    return answer.json()


def counts(items):
    return {i["label"]: (i["leads"], i["enrolled"]) for i in items}


def test_report_counts_real_leads(client, db, signed_in):
    send(client, 0, **GOOGLE)
    send(client, 1, utm_source="google", utm_campaign="pgda-2026")
    send(client, 2, utm_source="facebook", utm_campaign="open-day")
    send(client, 3)
    send(client, 4, seconds=0.5)  # spam: never counted
    a, b, c, d, _ = rows(db)
    for row, day in zip((a, b, c, d), (date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 9), date(2026, 11, 20)), strict=True):
        received(db, row.id, datetime.combine(day, datetime.min.time()) + timedelta(hours=6))
    signed_in("admin")
    client.patch(f"{PGDA}/leads/{a.id}", json={"lead_status": "enrolled"})
    client.patch(f"{PGDA}/leads/{c.id}", json={"lead_status": "enrolled"})
    client.patch(f"{PGDA}/leads/{b.id}", json={"lead_status": "contacted"})

    r = report(client, date_from="2026-11-01", date_to="2026-12-31")
    assert (r["total"], r["enrolled"], r["conversion"]) == (4, 2, 0.5)
    assert counts(r["by_status"]) == {"New": (1, 0), "Contacted": (1, 0), "Follow-up": (0, 0), "Applied": (0, 0), "Enrolled": (2, 2), "Not interested": (0, 0)}
    assert counts(r["by_source"]) == {"google": (2, 1), "facebook": (1, 1), "Direct / Unattributed": (1, 0)}
    assert counts(r["by_campaign"]) == {"pgda-2026": (2, 1), "open-day": (1, 1), "No campaign": (1, 0)}
    assert next(c for c in r["by_source"] if c["label"] == "Direct / Unattributed")["key"] == "__none__"

    daily = {p["start"]: p["leads"] for p in r["daily"]}
    assert len(r["daily"]) == 61 and daily["2026-12-01"] == 1 and daily["2026-12-02"] == 1 and daily["2026-12-03"] == 0
    weekly = {p["start"]: (p["leads"], p["enrolled"]) for p in r["weekly"]}
    assert weekly["2026-11-30"] == (2, 1) and weekly["2026-12-07"] == (1, 1) and weekly["2026-11-16"] == (1, 0)
    assert [(p["start"], p["leads"]) for p in r["monthly"]] == [("2026-11-01", 1), ("2026-12-01", 3)]

    only_google = report(client, source="google")
    assert (only_google["total"], only_google["enrolled"]) == (2, 1)
    direct = report(client, source="__none__")
    assert direct["total"] == 1
    december = report(client, date_from="2026-12-01", date_to="2026-12-31", campaign="pgda-2026")
    assert (december["total"], december["enrolled"], december["conversion"]) == (2, 1, 0.5)


def test_report_with_no_leads_and_a_backwards_period(client, db, signed_in):
    signed_in("admin")
    empty = report(client, date_from="2026-12-01", date_to="2026-12-07")
    assert (empty["total"], empty["conversion"], len(empty["daily"])) == (0, None, 7)
    assert client.get(f"{PGDA}/reports", params={"date_from": "2026-12-08", "date_to": "2026-12-01"}).status_code == 422


def test_report_export(client, db, signed_in):
    send(client, 0, **GOOGLE)
    signed_in("admin")
    book = zipfile.ZipFile(io.BytesIO(client.get(f"{PGDA}/reports/export", params={"format": "xlsx"}).content))
    names = re.findall(r'<sheet name="([^"]+)"', book.read("xl/workbook.xml").decode())
    assert names == ["Summary", "By status", "By source", "By campaign", "Daily", "Weekly", "Monthly"]
    assert "Enrolment conversion rate" in book.read("xl/worksheets/sheet1.xml").decode()
    text = client.get(f"{PGDA}/reports/export", params={"format": "csv"}).content.decode("utf-8-sig")
    assert "By source" in text and "google,1,0,0.0%" in text


def test_filter_choices_come_from_the_leads(client, db, signed_in):
    send(client, 0, **GOOGLE)
    send(client, 1)
    signed_in("admin")
    assert client.get(f"{PGDA}/filters").json() == {"sources": ["google", ""], "campaigns": ["pgda-2026", ""]}

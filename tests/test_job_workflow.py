"""From a submitted job to a listing: draft, approval, rejection, and jobs for members only."""

import threading

import pytest
from sqlalchemy import select

from app.db.session import SessionLocal
from app.modules.audit.model import AuditLog
from app.modules.auth.service import AuthenticatedUser
from app.modules.content.model import ContentSection
from app.modules.enquiries import jobs
from app.modules.enquiries.model import Enquiry
from app.modules.media.model import MediaAsset
from app.modules.users.model import User
from tests.test_job_submissions import picture, rows, send


ADMIN = "/api/v1/admin/enquiries"
CAREERS = "/api/v1/admin/content/pages/careers"

pytestmark = pytest.mark.usefixtures("media_root")


@pytest.fixture
def submitted(client, db, make_user, login):
    assert send(client).status_code == 201
    make_user("publisher")
    login()
    board = {
        "intro": {"heading": "Connect *talent*\nwith us", "text": "Text"},
        "jobs": {"title": "Jobs", "subtitle": "New", "empty_title": "None", "empty_text": "None", "apply_label": "Apply"},
    }
    for key, data in board.items():
        saved = client.put(f"{CAREERS}/sections/{key}", json={"version": 0, "data": data})
        assert saved.status_code == 200, saved.text
        assert client.post(f"{CAREERS}/sections/{key}/publish", json={"version": saved.json()["version"]}).status_code == 200
    return rows(db)[0]


def make_draft(client, enquiry):
    return client.post(f"{ADMIN}/{enquiry.id}/job")


def section(client, key):
    return client.get(f"{CAREERS}/sections/{key}").json()


def publish(client, key, **body):
    return client.post(f"{CAREERS}/sections/{key}/publish", json={"version": section(client, key)["version"], **body})


def on_website(client):
    return client.get("/api/v1/content/careers").json()["collections"]["listings"]


def state(client):
    return client.get(ADMIN, params={"source": "job"}).json()["items"][0]["job"]


def job_log(db):
    db.rollback()
    return [(e.action, e.user_id is not None) for e in db.scalars(select(AuditLog).where(AuditLog.entity_type == "enquiry").order_by(AuditLog.id))]


def test_draft_is_prefilled_and_waits_for_a_publisher(client, db, submitted, make_user, login):
    assert state(client) == {"state": "waiting", "key": None}
    answer = make_draft(client, submitted)
    assert answer.status_code == 201 and answer.json()["check"] == []
    key = answer.json()["key"]
    data = section(client, key)["data"]
    assert data.pop("posted_on")
    assert data == {
        "title": "Art Director", "company_name": "Sample Agency", "location": "Chennai", "job_type": "Full Time",
        "description": "Lead campaigns.\nThree years of experience.", "application_email": "jobs@agency.example.com",
        "website": "https://agency.example.com", "logo": submitted.logo_id, "members_only": False,
    }
    assert state(client) == {"state": "draft", "key": key}
    [logo] = rows(db, MediaAsset)
    assert on_website(client) == [] and not logo.is_public
    assert client.get(f"/api/v1/media/{logo.public_id}/web").status_code == 404

    make_user("editor", email="e@example.com")
    login("e@example.com")
    assert publish(client, key).status_code == 403 and on_website(client) == []
    assert client.post(f"{ADMIN}/{submitted.id}/job").status_code == 403
    assert client.post(f"{ADMIN}/{submitted.id}/job/reject").status_code == 403

    login()
    assert publish(client, key).status_code == 428  # the logo is private until someone agrees
    assert job_log(db) == [("job.draft_created", True)]
    assert publish(client, key, make_public=[logo.id]).status_code == 200
    assert [j["title"] for j in on_website(client)] == ["Art Director"]
    assert state(client) == {"state": "published", "key": key}
    assert rows(db)[0].status == "closed"
    assert job_log(db) == [("job.draft_created", True), ("job.approved", True)]
    assert client.post(f"{ADMIN}/{submitted.id}/job/reject").status_code == 409

    # A later edit of the same listing is not another approval.
    client.put(f"{CAREERS}/sections/{key}", json={"version": section(client, key)["version"], "data": {**section(client, key)["data"], "title": "Head of Art"}})
    assert publish(client, key).status_code == 200
    assert len(job_log(db)) == 2


def test_a_submission_is_converted_once(client, db, submitted):
    key = make_draft(client, submitted).json()["key"]
    again = make_draft(client, submitted)
    assert again.status_code == 409 and "already" in again.json()["detail"]
    assert len(client.get(f"{CAREERS}/collections/listings").json()["records"]) == 1

    # After its draft was deleted, a new one can be made.
    assert client.delete(f"{CAREERS}/sections/{key}", params={"version": 1}).status_code == 204
    assert state(client)["state"] == "waiting"
    second = make_draft(client, submitted).json()["key"]
    assert second != key and make_draft(client, submitted).status_code == 409


def test_two_people_at_once_make_one_draft(db, submitted):
    person, enquiry_id = db.scalar(select(User)), submitted.id
    db.commit()  # keeps the loaded account usable in the threads
    start, outcomes = threading.Barrier(4), []

    def convert():
        with SessionLocal() as session:
            enquiry = session.get(Enquiry, enquiry_id)
            start.wait()
            try:
                jobs.create_draft(session, AuthenticatedUser(person, 0, frozenset(), frozenset()), enquiry)
                outcomes.append("made")
            except jobs.NotPossible:
                session.rollback()
                outcomes.append("refused")

    threads = [threading.Thread(target=convert) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(outcomes) == ["made", "refused", "refused", "refused"]
    saved = [r for r in rows(db, ContentSection) if r.collection == "listings" and r.version > 0]
    assert len(saved) == 1 and len(job_log(db)) == 1


def test_rejecting_removes_the_draft(client, db, submitted):
    key = make_draft(client, submitted).json()["key"]
    body = client.post(f"{ADMIN}/{submitted.id}/job/reject").json()
    assert body["job"] == {"state": "rejected", "key": None} and body["status"] == "closed" and body["handled_by"] == "Test User"
    assert client.get(f"{CAREERS}/sections/{key}").status_code == 404
    assert client.post(f"{ADMIN}/{submitted.id}/job/reject").status_code == 409
    assert job_log(db) == [("job.draft_created", True), ("job.rejected", True)]
    assert all("@" not in str(e.changes) and "Agency" not in str(e.changes) for e in db.scalars(select(AuditLog).where(AuditLog.entity_type == "enquiry")))
    # Second thoughts: a draft can still be made, and then it is no longer rejected.
    assert make_draft(client, submitted).status_code == 201 and state(client)["state"] == "draft"


def test_rejecting_without_a_draft(client, db, submitted):
    assert client.post(f"{ADMIN}/{submitted.id}/job/reject").status_code == 200
    assert state(client) == {"state": "rejected", "key": None}


def test_text_that_does_not_fit_is_reported(client, db, submitted):
    words = "word " * 300
    long_mail = "a" * 60 + "@" + "b" * 60 + ".example.com"
    assert send(client, job_title="Planner", description=words, application_email=long_mail).status_code == 201
    enquiry = rows(db)[-1]
    answer = make_draft(client, enquiry).json()
    assert answer["check"] == ["Description", "Applications go to"]
    data = section(client, answer["key"])["data"]
    assert len(data["description"]) <= 600 and data["description"].endswith("word…") and data["application_email"] == ""
    assert publish(client, answer["key"], make_public=[enquiry.logo_id]).status_code == 422  # an empty address cannot go live


def test_other_enquiries_and_spam_are_refused(client, db, submitted):
    submitted = rows(db)[0]
    submitted.status = "spam"
    db.commit()
    assert make_draft(client, submitted).status_code == 409
    submitted.status, submitted.source = "new", "contact"
    db.commit()
    assert make_draft(client, submitted).status_code == 409
    assert client.post(f"{ADMIN}/{submitted.id}/job/reject").status_code == 409
    assert client.get(ADMIN).json()["items"][0]["job"] is None
    assert client.post(f"{ADMIN}/999999/job").status_code == 404


def test_member_jobs_never_reach_the_public(client, db, submitted):
    key = make_draft(client, submitted).json()["key"]
    now = section(client, key)
    client.put(f"{CAREERS}/sections/{key}", json={"version": now["version"], "data": {**now["data"], "members_only": True}})
    assert publish(client, key).status_code == 200  # nothing becomes public, so nothing to confirm
    answer = client.get("/api/v1/content/careers")
    assert answer.status_code == 200 and answer.json()["collections"]["listings"] == []
    assert "Art Director" not in answer.text
    assert client.get(f"{CAREERS}/preview").json()["collections"]["listings"] == []
    [logo] = rows(db, MediaAsset)
    assert not logo.is_public and client.get(f"/api/v1/media/{logo.public_id}/web").status_code == 404
    [record] = client.get(f"{CAREERS}/collections/listings").json()["records"]
    assert record["status"] == "published" and record["facts"]["audience"] == "members" and "Members only" in record["description"]

    now = section(client, key)
    client.put(f"{CAREERS}/sections/{key}", json={"version": now["version"], "data": {**now["data"], "members_only": False}})
    assert on_website(client) == [] and publish(client, key).status_code == 428
    assert publish(client, key, make_public=[logo.id]).status_code == 200 and len(on_website(client)) == 1

from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import select

from app.modules.enquiries.model import Enquiry
from app.modules.media.model import MediaAsset


SUBMIT = "/api/v1/enquiries/job"
ADMIN = "/api/v1/admin/enquiries"
JOB = {
    "email": "HR@Agency.example.com", "job_title": "Art Director", "location": "Chennai", "phoneNo": "98400 12345",
    "application_email": "jobs@agency.example.com", "company_name": "Sample Agency", "job_type": "Full Time",
    "description": "Lead campaigns.\r\nThree years of experience.", "website": "https://agency.example.com",
    "tagline": "", "video": "", "twitter_username": "", "fax": "", "seconds": "30",
}

pytestmark = pytest.mark.usefixtures("media_root")


def picture(colour=(200, 30, 30), kind="PNG") -> bytes:
    out = BytesIO()
    Image.new("RGB", (120, 80), colour).save(out, kind)
    return out.getvalue()


def send(client, logo=None, **changes):
    files = {"logo": logo or ("logo.png", picture(), "image/png")}
    return client.post(SUBMIT, data={**JOB, **changes}, files=files)


def test_webp_logo_is_accepted(client, db):
    assert send(client, ("logo.webp", picture(kind="WEBP"), "image/webp")).json() == {"received": True}
    [logo] = rows(db, MediaAsset)
    assert logo.mime_type == "image/webp" and not logo.is_public


def rows(db, model=Enquiry) -> list:
    db.rollback()
    db.expire_all()
    return list(db.scalars(select(model).order_by(model.id)))


def test_submission_waits_for_staff(client, db, make_user, login):
    assert send(client).json() == {"received": True}
    [row], [logo] = rows(db), rows(db, MediaAsset)
    assert (row.source, row.status, row.name, row.profile, row.mobile) == ("job", "new", "Sample Agency", "Art Director", "9840012345")
    assert row.message == (
        "Job type: Full Time\nLocation: Chennai\nApplications to: jobs@agency.example.com\n"
        "Website: https://agency.example.com\n\nLead campaigns.\nThree years of experience."
    )
    assert row.logo_id == logo.id and not logo.is_public and logo.uploaded_by is None
    assert client.get(f"/api/v1/media/{logo.public_id}/web").status_code == 404
    assert client.get("/api/v1/content/careers").json()["collections"].get("listings", []) == []

    make_user("admin", email="admin@example.com")
    login("admin@example.com")
    [item] = client.get(ADMIN, params={"source": "job"}).json()["items"]
    assert item["logo_id"] == logo.id
    assert client.get(f"/api/v1/admin/media/{logo.id}/files/thumb").status_code == 200
    assert client.delete(f"/api/v1/admin/media/{logo.id}").status_code == 409  # the submission needs it
    assert client.delete(f"{ADMIN}/{row.id}").status_code == 204
    assert client.delete(f"/api/v1/admin/media/{logo.id}").status_code == 204


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("email", "nobody"), ("application_email", ""), ("job_title", ""), ("job_title", "x" * 61), ("location", ""),
        ("company_name", "www.spam.example"), ("phoneNo", "123"), ("job_type", "Volunteer"), ("description", "Short"),
        ("website", "javascript:alert(1)"), ("video", "agency.example.com"), ("seconds", "-1"), ("status", "closed"),
    ],
)
def test_bad_fields_are_refused(client, db, field, value):
    answer = send(client, **{field: value})
    assert answer.status_code == 422 and answer.json()["detail"][0]["loc"][-1] == field
    assert rows(db) == [] and rows(db, MediaAsset) == []


@pytest.mark.parametrize(
    "logo",
    [
        ("logo.svg", b"<svg/>", "image/svg+xml"), ("logo.png", b"not a picture", "image/png"),
        ("logo.png", b"", "image/png"), ("file.pdf", b"%PDF-1.4", "application/pdf"),
        ("logo.png", b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024), "image/png"),
    ],
)
def test_bad_logos_are_refused(client, db, logo):
    answer = send(client, logo)
    assert answer.status_code == 422 and answer.json()["detail"][0]["loc"][-1] == "logo"
    assert rows(db) == [] and rows(db, MediaAsset) == []


def test_logo_is_required(client, db):
    assert client.post(SUBMIT, data=JOB).status_code == 422
    assert client.post(SUBMIT, json=JOB).status_code == 422


@pytest.mark.parametrize("sign", [{"fax": "1"}, {"seconds": "0.5"}])
def test_robots_leave_no_file(client, db, sign):
    assert send(client, **sign).status_code == 201
    assert [(row.status, row.logo_id) for row in rows(db)] == [("spam", None)]
    assert rows(db, MediaAsset) == []


def test_repeats_share_the_logo_and_are_limited(client, db):
    assert [send(client).status_code for _ in range(2)] == [201, 201]
    assert len(rows(db)) == 1
    assert send(client, job_title="Copywriter").status_code == 201
    assert send(client, job_title="Planner").status_code == 201
    assert send(client, ("new.png", picture((1, 2, 3)), "image/png"), job_title="Producer").status_code == 429
    assert len(rows(db)) == 3 and len(rows(db, MediaAsset)) == 1

"""The events calendar: import, dates and times, records in date order, slugs, filters,
publishing, permissions, posters and website refresh. The record machinery itself is
covered in test_about.py."""

from datetime import datetime
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.modules.content import site
from app.modules.content.events import slugify, timing
from app.modules.content.model import ContentRevision
from app.modules.content.pages import PAGES
from app.modules.content.registry import ContentInvalid
from app.modules.media.model import MediaAsset
from scripts.import_events import import_events
from scripts.importing import _pictures, load_content


PAGE = "/api/v1/admin/content/pages/events"
LIST = f"{PAGE}/collections/events"
PUBLIC = "/api/v1/content/events"
BUILT_IN = load_content("events")
EVENTS = {key: data for key, data in BUILT_IN.items() if key.startswith("events~")}


@pytest.fixture
def images(tmp_path):
    folder = tmp_path / "posters"
    folder.mkdir()
    for number, picture in enumerate(_pictures(list(EVENTS.values()))):
        Image.new("RGB", (30 + number, 40), (number, 90, 60)).save(folder / picture.file)
    return folder


@pytest.fixture
def imported(db, media_root, images):
    result = import_events(db, images)
    db.rollback()
    return result


@pytest.fixture
def signed_in(make_user, login):
    def sign_in(role):
        make_user(role, email=f"{role}@example.com")
        assert login(f"{role}@example.com").status_code == 200

    return sign_in


@pytest.fixture
def refreshed(monkeypatch):
    calls = []
    monkeypatch.setattr(site, "refresh", lambda page: calls.append(page.path) or True)
    return calls


def detail(client, key) -> dict:
    return client.get(f"{PAGE}/sections/{key}").json()


def save(client, key, **changes):
    now = detail(client, key)
    return client.put(f"{PAGE}/sections/{key}", json={"version": now["version"], "data": {**now["data"], **changes}})


def act(client, key, action, **body):
    return client.post(f"{PAGE}/sections/{key}/{action}", json={"version": detail(client, key)["version"], **body})


def add(client, title, **fields):
    created = client.post(f"{LIST}/records", json={"data": {"title": title}})
    assert created.status_code == 201, created.text
    key = created.json()["key"]
    if fields:
        assert save(client, key, **fields).status_code == 200
    return key


def public_events(client) -> list[dict]:
    return client.get(PUBLIC).json()["collections"].get("events", [])


GOOD = {"kind": "Special Talk", "pillar": "inspire", "start_date": "2027-02-05", "start_time": "18:00", "end_time": "19:30"}


# --- Import ----------------------------------------------------------------

def test_import(client, imported):
    done, kept = imported
    assert set(done) == BUILT_IN.keys() and kept == []

    page = client.get(PUBLIC).json()
    assert list(page["sections"]) == ["intro", "pillars", "list"]
    events = page["collections"]["events"]
    assert len(events) == 103
    # Newest first, as the archive lists them, whatever their order in the file.
    assert [e["start_date"] for e in events] == sorted((e["start_date"] for e in events), reverse=True)
    first = events[0]
    assert (first["slug"], first["start_date"], first["start_time"], first["end_time"]) == (
        "adtalks-17-fear-handled-the-mechanics-of-courage-by-ashish-khazanchi", "2026-01-23", "18:00", "19:30",
    )
    assert client.get(first["poster"]["url"]).status_code == 200
    assert sum(e["poster"] is None for e in events) == 1  # the Brand Quiz poster is missing in the archive
    assert "5th-ad-club-tennis-ball-cricket-tournament-2018-2" in {e["slug"] for e in events}
    assert sum(bool(e["notes"]) for e in events) == 63
    assert [p["title"] for p in page["sections"]["pillars"]["pillars"]] == ["01 - Inspire", "02 - Educate", "03 - Engage"]


def test_import_again_keeps_every_admin_decision(client, db, imported, images, signed_in):
    signed_in("publisher")
    assert save(client, "events~124", venue="Edited venue").status_code == 200
    assert act(client, "events~125", "unpublish").status_code == 200
    assert client.delete(f"{PAGE}/sections/events~125", params={"version": detail(client, "events~125")["version"]}).status_code == 204
    count = lambda: (db.scalar(select(func.count(ContentRevision.id))), db.scalar(select(func.count(MediaAsset.id))))  # noqa: E731
    before = count()
    db.rollback()

    done, kept = import_events(db, images)

    assert done == [] and len(kept) == len(BUILT_IN) and count() == before
    assert detail(client, "events~124")["data"]["venue"] == "Edited venue"
    assert len(public_events(client)) == 102  # the deleted one stays deleted


# --- Dates, times and time zone -------------------------------------------

def at(moment: str) -> datetime:
    return datetime.fromisoformat(moment)


EVENING = {"start_date": "2026-12-17", "end_date": "", "start_time": "18:00", "end_time": "19:30"}


@pytest.mark.parametrize(
    ("event", "moment", "expected"),
    [
        # 6 pm in Chennai is 12:30 UTC.
        (EVENING, "2026-12-17T12:29:59+00:00", "upcoming"),
        (EVENING, "2026-12-17T12:30:00+00:00", "ongoing"),
        (EVENING, "2026-12-17T19:29:59+05:30", "ongoing"),
        (EVENING, "2026-12-17T14:00:00+00:00", "past"),
        # Without an end time the event lasts to midnight in Chennai, not in UTC.
        ({**EVENING, "end_time": ""}, "2026-12-17T18:29:59+00:00", "ongoing"),
        ({**EVENING, "end_time": ""}, "2026-12-17T18:30:00+00:00", "past"),
        # Just after midnight in Chennai is still the day before in UTC.
        ({**EVENING, "start_date": "2026-12-18", "start_time": "00:30", "end_time": ""}, "2026-12-17T18:59:00+00:00", "upcoming"),
        ({**EVENING, "start_date": "2026-12-18", "start_time": "00:30", "end_time": ""}, "2026-12-17T19:00:00+00:00", "ongoing"),
        # Over several days
        ({**EVENING, "end_date": "2026-12-19", "end_time": "17:00"}, "2026-12-18T23:00:00+05:30", "ongoing"),
        ({**EVENING, "end_date": "2026-12-19", "end_time": "17:00"}, "2026-12-19T17:00:00+05:30", "past"),
        # A time in another zone counts by the instant, not by its numbers.
        (EVENING, "2026-12-17T07:29:00-05:00", "upcoming"),
        (EVENING, "2026-12-17T07:30:00-05:00", "ongoing"),
    ],
)
def test_timing(event, moment, expected):
    assert timing(event, at(moment)) == expected


@pytest.mark.parametrize(
    ("changes", "where"),
    [
        ({"start_date": "2027-02-30"}, ("start_date",)),
        ({"start_date": "05/02/2027"}, ("start_date",)),
        ({"start_time": "6:00 PM"}, ("start_time",)),
        ({"start_time": "24:00"}, ("start_time",)),
        ({"end_date": "2027-02-04"}, ("end_date",)),
        ({"end_time": "18:00"}, ("end_time",)),
        ({"slug": "Has Spaces"}, ("slug",)),
        ({"slug": "double--hyphen"}, ("slug",)),
        ({"pillar": "other"}, ("pillar",)),
        ({"kind": "Leadership Workshops!"}, ("kind",)),
        ({"fee_type": "paid", "member_fee": "", "non_member_fee": "500"}, ("member_fee",)),
        ({"member_fee": "3.50"}, ("member_fee",)),
        ({"streaming_link": "javascript:alert(1)"}, ("streaming_link",)),
    ],
)
def test_limits(changes, where):
    section = PAGES["events"].section("events~x")
    good = {**section.blank(), **GOOD, "title": "A talk", "slug": "a-talk"}
    section.validate(good, publishing=True)
    with pytest.raises(ContentInvalid) as error:
        section.validate({**good, **changes}, publishing=True)
    assert [path for path, _ in error.value.errors] == [where]


def test_events_over_several_days_and_paid_events_in_words():
    section = PAGES["events"].section("events~x")
    good = {**section.blank(), **GOOD, "title": "A talk", "slug": "a-talk"}
    section.validate({**good, "end_date": "2027-02-06", "end_time": "10:00"}, publishing=True)
    section.validate({**good, "fee_type": "paid", "fee_note": "Rupees five hundred only"}, publishing=True)


def test_slugify():
    assert slugify("#ADTALKS 18 – ‘The Big Idea’ — Café!") == "adtalks-18-the-big-idea-cafe"


# --- Records ---------------------------------------------------------------

def test_event_from_draft_to_public_and_back(client, imported, signed_in, refreshed):
    signed_in("publisher")
    key = add(client, "#AdTalks 18 – The Big Idea")
    assert detail(client, key)["data"]["slug"] == "adtalks-18-the-big-idea"

    refused = act(client, key, "publish")
    assert refused.status_code == 422
    assert {e["path"][0] for e in refused.json()["errors"]} == {"kind", "start_date", "start_time"}
    assert "adtalks-18-the-big-idea" not in {e["slug"] for e in public_events(client)}

    assert save(client, key, **GOOD).status_code == 200
    assert act(client, key, "publish").status_code == 200
    assert refreshed == ["/events"]
    # In date order, whatever the order it was added in.
    assert public_events(client)[0]["slug"] == "adtalks-18-the-big-idea"

    # A change is a draft until it is published.
    assert save(client, key, venue="New venue", start_date="2020-01-01").status_code == 200
    assert public_events(client)[0]["venue"] == ""
    preview = client.get(f"{PAGE}/preview").json()["collections"]["events"]
    order = [(e["start_date"], e["start_time"]) for e in preview]
    assert order == sorted(order, reverse=True) and len(preview) == 104  # drafts too, in their date order
    assert act(client, key, "publish").status_code == 200
    assert public_events(client)[0]["slug"] != "adtalks-18-the-big-idea"

    restored = act(client, key, "revisions/2/restore")
    assert restored.status_code == 200 and restored.json()["data"]["start_date"] == "2027-02-05"

    assert act(client, key, "unpublish").status_code == 200
    assert "adtalks-18-the-big-idea" not in {e["slug"] for e in public_events(client)}
    assert client.delete(f"{PAGE}/sections/{key}", params={"version": detail(client, key)["version"]}).status_code == 204
    assert client.get(f"{PAGE}/sections/{key}").status_code == 404


def test_published_events_cannot_be_deleted(client, imported, signed_in):
    signed_in("admin")
    response = client.delete(f"{PAGE}/sections/events~124", params={"version": detail(client, "events~124")["version"]})
    assert response.status_code == 400


def test_duplicate_slugs(client, imported, signed_in):
    signed_in("publisher")
    taken = "adtalks-17-fear-handled-the-mechanics-of-courage-by-ashish-khazanchi"
    key = add(client, "Copy", slug=taken, **GOOD)
    refused = act(client, key, "publish")
    assert refused.status_code == 422
    assert refused.json()["errors"] == [{"path": ["slug"], "message": f"“{taken}” is already on the website"}]
    # Free again once the other event is off the website.
    assert act(client, "events~124", "unpublish").status_code == 200
    assert act(client, key, "publish").status_code == 200


def test_events_keep_their_date_order(client, imported, signed_in):
    signed_in("publisher")
    seen = [record["key"] for record in client.get(LIST).json()["records"]]
    reorder = client.put(f"{LIST}/order", json={"seen": seen, "order": seen[::-1]})
    assert reorder.status_code == 409 and "by date" in reorder.text
    assert client.post(f"{LIST}/order/publish", json={"seen": seen}).status_code == 409


def test_admin_list_filters(client, imported, signed_in):
    signed_in("editor")
    key = add(client, "Next month", **{**GOOD, "start_date": "2027-01-20", "pillar": "educate"})
    listing = client.get(LIST).json()
    assert listing["orderable"] is False and listing["order_changed"] is False
    assert [f["id"] for f in listing["filters"]] == ["when", "pillar"]
    records = {r["key"]: r for r in listing["records"]}
    assert len(records) == 104
    assert records[key]["facts"] == {"when": "upcoming", "pillar": "educate", "date": "2027-01-20"}
    assert records["events~124"]["facts"]["when"] == "past"
    assert records["events~124"]["description"].startswith("#AdTalks · 23 Jan 2026 · Unwind Pub")
    assert listing["records"][0]["key"] == key  # newest first


# --- Permissions, posters, refresh ------------------------------------------

def test_editors_never_change_the_website(client, imported, signed_in, refreshed):
    signed_in("editor")
    before = client.get(PUBLIC).json()
    key = add(client, "Editor's draft", **GOOD)
    assert act(client, key, "publish").status_code == 403
    assert act(client, "events~124", "unpublish").status_code == 403
    assert save(client, "events~124", title="Changed by an editor").status_code == 200
    assert client.get(PUBLIC).json() == before and refreshed == []


def test_events_need_a_session(client, imported):
    assert client.get(LIST).status_code == 401
    assert client.post(f"{LIST}/records", json={"data": {"title": "x"}}).status_code == 401
    assert client.get(f"{PAGE}/preview").status_code == 401


def test_events_are_private_without_the_list(client, imported, signed_in):
    signed_in("publisher")
    assert act(client, "list", "unpublish").status_code == 200
    assert public_events(client) == []


def test_posters_are_protected_and_private_ones_need_confirmation(client, imported, signed_in):
    signed_in("publisher")
    poster = detail(client, "events~124")["data"]["poster"]
    usages = client.get(f"/api/v1/admin/media/{poster}").json()["usages"]
    assert usages and usages[0]["label"] == "Events"
    assert client.delete(f"/api/v1/admin/media/{poster}").status_code == 409

    out = BytesIO()
    Image.new("RGB", (60, 90), (200, 10, 10)).save(out, "PNG")
    new = client.post("/api/v1/admin/media", files={"files": ("poster.png", out.getvalue(), "image/png")})
    private = new.json()["uploaded"][0]["id"]
    assert save(client, "events~124", poster=private).status_code == 200
    asked = act(client, "events~124", "publish")
    assert asked.status_code == 428 and [m["id"] for m in asked.json()["private_media"]] == [private]
    assert act(client, "events~124", "publish", make_public=[private]).status_code == 200


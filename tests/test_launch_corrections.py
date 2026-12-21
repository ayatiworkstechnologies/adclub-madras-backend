"""The launch corrections of imported content: published once, and never over an administrator's edit."""

import pytest

from app.modules.content import service, site
from app.modules.content.pages import PAGES
from scripts.importing import IMPORTER
from scripts.launch_corrections import NEW_MESSAGE, OLD_MESSAGE, apply, plan
from tests.test_events import images, imported, signed_in  # noqa: F401


@pytest.fixture
def old_links(client, db, imported, monkeypatch):  # noqa: F811
    """The events page as it was imported before, with links to pages that do not exist."""
    monkeypatch.setattr(site, "refresh", lambda page: True)
    page = PAGES["events"]
    section = page.section("pillars")
    now = service.read_section(db, page, section)
    for programme, link in zip(now.data["pillars"][0]["programmes"], ("/maddys", "/programmes/adtalks", "", "/programmes/sparks")):
        programme["link"] = link
    saved = service.save_draft(db, IMPORTER, page, section, now.version, now.data)
    service.publish(db, IMPORTER, page, {"pillars": saved.version})


def links(client) -> list[str]:
    pillars = client.get("/api/v1/content/events").json()["sections"]["pillars"]["pillars"]
    return [p["link"] for p in pillars[0]["programmes"]]


def test_dead_links_are_removed_once(client, db, old_links):
    changes, skipped = plan(db)
    assert [c[:2] for c in changes] == [("events", "pillars")] and skipped == []
    assert links(client) == ["/maddys", "/programmes/adtalks", "", "/programmes/sparks"]  # planning writes nothing
    assert apply(db, changes) == {"events": True}
    assert links(client) == ["", "", "", ""]
    assert client.get("/api/v1/content/events").json()["sections"]["pillars"]["pillars"][1]["programmes"][0]["link"] == "/pgda/2026-2027"
    assert plan(db) == ([], [])


def test_an_edited_section_is_left_alone(client, db, old_links, signed_in):  # noqa: F811
    signed_in("editor")
    url = "/api/v1/admin/content/pages/events/sections/pillars"
    now = client.get(url).json()
    now["data"]["pillars"][0]["subtitle"] = "Edited by a person."
    assert client.put(url, json={"version": now["version"], "data": now["data"]}).status_code == 200
    db.rollback()
    assert plan(db) == ([], ["events/pillars"])


def test_message_without_events(client, db, monkeypatch):
    monkeypatch.setattr(site, "refresh", lambda page: True)
    page = PAGES["homepage"]
    section = page.section("upcoming-events")
    data = {"heading": "Upcoming *events*", "description": "Talks.", "button_label": "All", "button_link": "/events", "empty_message": OLD_MESSAGE}
    saved = service.save_draft(db, IMPORTER, page, section, 0, data)
    service.publish(db, IMPORTER, page, {"upcoming-events": saved.version})
    apply(db, plan(db)[0])
    assert client.get("/api/v1/content/homepage").json()["sections"]["upcoming-events"]["empty_message"] == NEW_MESSAGE

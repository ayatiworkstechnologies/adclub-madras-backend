"""The reviewed replacement of links to /maddys: shown first, saved as drafts, never published."""

from app.modules.content import service
from app.modules.content.pages import PAGES
from scripts.importing import IMPORTER
from scripts.update_maddys_links import plan
from tests.test_events import images, imported, signed_in  # noqa: F401


def test_links_become_drafts_for_review(client, db, imported, signed_in):  # noqa: F811
    page = PAGES["events"]
    section = page.section("pillars")
    data = service.read_section(db, page, section).data
    data["pillars"][0]["programmes"][0]["link"] = "/maddys"
    detail = service.save_draft(db, IMPORTER, page, section, service.read_section(db, page, section).version, data)
    service.publish(db, IMPORTER, page, {"pillars": detail.version})

    changes, skipped = plan(db)
    assert [(c[0], c[1], c[4]) for c in changes] == [("events", "pillars", [("pillars", 0, "programmes", 0, "link")])]
    assert skipped == []

    slug, key, version, new, _ = changes[0]
    service.save_draft(db, IMPORTER, page, section, version, new)
    signed_in("editor")
    draft = client.get("/api/v1/admin/content/pages/events/sections/pillars").json()
    assert draft["status"] == "changed" and draft["data"]["pillars"][0]["programmes"][0]["link"] == ""
    live = client.get("/api/v1/content/events").json()["sections"]["pillars"]
    assert live["pillars"][0]["programmes"][0]["link"] == "/maddys"  # until a publisher publishes it
    assert plan(db) == ([], [])  # the draft no longer links there

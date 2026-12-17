"""Content saved before a rule was tightened: it is kept and reported, never cut, and only a
save that fits the current rules goes through. Uses the membership page, whose benefit limits
were tightened after its content was first saved."""

import pytest
from sqlalchemy import select

from app.modules.content.model import ContentRevision, ContentSection
from scripts.check_content import check
from tests.test_membership import act, detail, imported, images, save, signed_in  # noqa: F401


PAGE = "/api/v1/admin/content/pages/membership"
KEY = "why-become-a-member"
LONG = "Mentorship & Masterclasses"  # 26 characters; the limit is now 22


@pytest.fixture
def loosely_saved(db, imported):  # noqa: F811
    """The draft as an older, looser version of the page allowed it."""
    row = db.scalar(select(ContentSection).where(ContentSection.page_slug == "membership", ContentSection.section_key == KEY))
    revision = db.get(ContentRevision, row.draft_revision_id)
    data = {**revision.data, "benefits": [{**revision.data["benefits"][0], "title": LONG}, *revision.data["benefits"][1:]]}
    revision.data = data
    db.commit()
    return revision.number


def test_the_editor_keeps_values_that_break_new_rules(client, signed_in, loosely_saved):  # noqa: F811
    signed_in("editor")
    shown = detail(client, KEY)
    assert len(shown["data"]["benefits"]) == 4 and shown["data"]["benefits"][0]["title"] == LONG
    assert shown["problems"] == [{"path": ["benefits", 0, "title"], "message": "Use at most 22 characters"}]

    # Saving it unchanged is refused, so nothing is cut or lost.
    refused = save(client, KEY)
    assert refused.status_code == 422 and refused.json()["errors"][0]["path"] == ["benefits", 0, "title"]
    assert detail(client, KEY)["data"]["benefits"][0]["title"] == LONG

    rows = shown["data"]["benefits"]
    assert save(client, KEY, benefits=[{**rows[0], "title": "Mentors & Masterclass."}, *rows[1:]]).status_code == 200
    assert detail(client, KEY)["problems"] == []


def test_history_and_restore_keep_old_versions_whole(client, signed_in, loosely_saved):  # noqa: F811
    signed_in("publisher")
    old = client.get(f"{PAGE}/sections/{KEY}/revisions/{loosely_saved}").json()
    assert old["data"]["benefits"][0]["title"] == LONG and old["problems"][0]["path"] == ["benefits", 0, "title"]

    rows = detail(client, KEY)["data"]["benefits"]
    assert save(client, KEY, benefits=[{**rows[0], "title": "Short."}, *rows[1:]]).status_code == 200
    restored = act(client, KEY, f"revisions/{loosely_saved}/restore")
    assert restored.status_code == 200
    assert restored.json()["data"]["benefits"][0]["title"] == LONG and len(restored.json()["data"]["benefits"]) == 4
    assert restored.json()["problems"][0]["path"] == ["benefits", 0, "title"]
    # Another change cannot be saved until the marked value fits.
    assert save(client, KEY, quote="A new quote.").status_code == 422


def test_the_check_lists_every_version_that_no_longer_fits(db, loosely_saved):
    findings = check(db)
    assert [(f.page, f.section, f.revision, f.state) for f in findings] == [("membership", KEY, loosely_saved, "published")]
    assert findings[0].errors[0][0] == ("benefits", 0, "title")

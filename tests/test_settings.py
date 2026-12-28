"""Site settings and policy pages: import, editing and permissions, drafts, publishing and the
refresh of every page, restoring, logo protection, and which links menus may hold."""

from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.modules.content import site
from app.modules.content.model import ContentRevision
from app.modules.content.settings import link_problem
from scripts.import_settings import import_settings
from scripts.importing import load_content


ADMIN = "/api/v1/admin/content/pages"
PUBLIC = "/api/v1/content"


@pytest.fixture
def imported(db, media_root, tmp_path):
    result = import_settings(db, tmp_path)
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
    monkeypatch.setattr(site, "refresh", lambda page: calls.append(page.slug) or True)
    return calls


def detail(client, slug, key) -> dict:
    return client.get(f"{ADMIN}/{slug}/sections/{key}").json()


def save(client, slug, key, **changes):
    now = detail(client, slug, key)
    return client.put(f"{ADMIN}/{slug}/sections/{key}", json={"version": now["version"], "data": {**now["data"], **changes}})


def act(client, slug, key, action, **body):
    return client.post(f"{ADMIN}/{slug}/sections/{key}/{action}", json={"version": detail(client, slug, key)["version"], **body})


def live(client, slug="settings") -> dict:
    return client.get(f"{PUBLIC}/{slug}").json()["sections"]


def problems(answer) -> dict[str, str]:
    assert answer.status_code == 422, answer.text
    return {".".join(map(str, e["path"])): e["message"] for e in answer.json()["errors"]}


def test_import_and_again(client, db, imported, tmp_path, signed_in):
    done, kept = imported
    expected = {f"{slug}/{key}" for slug in ("settings", "legal") for key in load_content(slug)}
    assert set(done) == expected and kept == []

    sections = live(client)
    assert sections["identity"]["name"] == "Advertising Club Madras"
    assert [l["label"] for l in sections["header"]["links"]][:2] == ["About Us", "Programmes"]
    assert [g["title"] for g in sections["header"]["groups"]] == ["Programmes", "Events"]
    assert sections["contact"]["address"] == "57, Bazullah Road,\nT. Nagar, Chennai – 600 017"
    assert client.get(f"{PUBLIC}/settings").json()["seo"]["title"] == "Advertising Club Madras"
    legal = live(client, "legal")
    assert [legal[k]["title"] for k in ("privacy-policy", "terms", "refund-cancellation")] == [
        "Privacy Policy", "Terms & Conditions", "Refund and Cancellation",
    ]
    assert legal["privacy-policy"]["effective_date"] == "13th March 2017"
    contact = legal["refund-cancellation"]["parts"][-1]["blocks"]
    assert [b["kind"] for b in contact] == ["links", "lines"]

    signed_in("admin")
    assert save(client, "settings", "identity", tagline="Edited tagline").status_code == 200
    count = lambda: db.scalar(select(func.count(ContentRevision.id)))  # noqa: E731
    before = count()
    db.rollback()
    assert import_settings(db, tmp_path)[0] == [] and count() == before
    assert detail(client, "settings", "identity")["data"]["tagline"] == "Edited tagline"


def test_draft_publish_restore_and_refresh(client, imported, signed_in, refreshed):
    for role in ("editor", "publisher"):  # they may look, but site settings take `settings.manage`
        signed_in(role)
        assert save(client, "settings", "header", tagline="x").status_code == 403
        assert act(client, "settings", "header", "publish").status_code == 403
        assert act(client, "legal", "terms", "unpublish").status_code == 403
        assert act(client, "settings", "header", "revisions/1/restore").status_code == 403

    signed_in("admin")
    links = detail(client, "settings", "header")["data"]["links"]
    hidden = [{**links[0], "visible": False}, *links[1:]]
    assert save(client, "settings", "header", links=hidden, tagline="New line").status_code == 200
    assert live(client)["header"]["tagline"] == "Disrupt with distinction."  # drafts stay private
    assert act(client, "settings", "header", "publish").status_code == 200
    assert refreshed == ["settings"]  # the website refreshes every page that shows them
    header = live(client)["header"]
    assert header["tagline"] == "New line" and header["links"][0]["visible"] is False

    restored = act(client, "settings", "header", "revisions/1/restore")
    assert restored.status_code == 200 and restored.json()["data"]["tagline"] == "Disrupt with distinction."
    assert live(client)["header"]["tagline"] == "New line"  # until published
    assert act(client, "settings", "header", "publish").status_code == 200
    assert live(client)["header"]["tagline"] == "Disrupt with distinction."


def test_settings_need_a_session_and_sign_in_does_not_need_them(client, imported, signed_in, make_user, login):
    assert client.get(f"{ADMIN}/settings/sections/identity").status_code == 401
    assert client.get(f"{ADMIN}/settings/preview").status_code == 401
    signed_in("admin")
    for key in ("identity", "header", "footer", "contact", "social", "gallery-period", "seo"):
        assert act(client, "settings", key, "unpublish").status_code == 200
    assert live(client) == {}
    make_user("admin", email="other-admin@example.com")
    assert login("other-admin@example.com").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 200


@pytest.mark.parametrize(
    ("link", "ok"),
    [
        ("/about", True), ("/events", True), ("/events/adtalks-17-fear-handled", True), ("/gallery/maddys-2025", True),
        ("/contact#form", True), ("/pgda/2026-2027", True), ("https://example.org/x", True),
        ("/login", False), ("/member/dashboard", False), ("/admin", False), ("/maddys", False), ("/events/register", False),
        ("/programmes", False), ("/nowhere", False), ("about", False), ("https://", False), ("/events/Bad_Slug", False),
    ],
)
def test_where_menu_links_may_lead(link, ok):
    assert (link_problem(link) is None) is ok


def test_menu_links_are_checked(client, imported, signed_in):
    signed_in("admin")
    data = detail(client, "settings", "header")["data"]
    links = data["links"]
    groups = data["groups"]
    bad_group = [{**groups[0], "links": [{**groups[0]["links"][0], "link": "/login"}]}, groups[1]]
    found = problems(save(client, "settings", "header", links=[{**links[0], "link": "javascript:alert(1)"}, *links[1:]]))
    assert "links.0.link" in found
    found = problems(save(client, "settings", "header", links=[{**links[0], "link": "/members"}, *links[1:]], groups=bad_group))
    assert set(found) == {"links.0.link", "groups.0.links.0.link"}
    assert save(client, "settings", "header", groups=groups[:1]).status_code == 200
    assert "groups" in problems(act(client, "settings", "header", "publish"))
    assert save(client, "settings", "header", groups=groups, links=[{**l, "visible": False} for l in links]).status_code == 200
    assert "links" in problems(act(client, "settings", "header", "publish"))
    assert "button_link" in problems(save(client, "settings", "footer", button_link="/login"))
    assert "legal_links.0.link" in problems(save(client, "settings", "footer", legal_links=[{"label": "x", "link": "/nope"}]))


def test_member_login_button(client, imported, signed_in):
    """The owner asked for a Member Login button (23 Dec 2026). Content saved before it existed
    shows it, leading to the sign-in page; an empty label hides it."""
    signed_in("admin")
    data = detail(client, "settings", "header")["data"]
    assert (data["member_label"], data["member_link"]) == ("Member Login", "/login")
    assert "member_link" in problems(save(client, "settings", "header", member_link=""))
    assert "member_link" in problems(save(client, "settings", "header", member_link="/admin"))
    assert "member_link" in problems(save(client, "settings", "header", member_link="javascript:alert(1)"))
    assert save(client, "settings", "header", member_label="", member_link="").status_code == 200
    assert save(client, "settings", "header", member_label="Members", member_link="https://example.org/login").status_code == 200
    assert save(client, "settings", "header", member_label="Member Login", member_link="/login").status_code == 200
    # Only this button may lead to /login: menus and the footer still may not.
    assert link_problem("/login") is not None


def test_contact_and_social_rules(client, imported, signed_in):
    signed_in("admin")
    assert "email" in problems(save(client, "settings", "contact", email="nobody"))
    assert "address" in problems(save(client, "settings", "contact", address="a\nb\nc"))
    assert "gst" in problems(save(client, "settings", "contact", gst="123"))
    assert "linkedin" in problems(save(client, "settings", "social", linkedin="https://evil.example/linkedin.com"))
    assert "instagram" in problems(save(client, "settings", "social", instagram="http://instagram.com/x"))
    assert save(client, "settings", "social", linkedin="https://www.linkedin.com/company/x", instagram="https://instagram.com/x").status_code == 200


def test_logo_is_protected_and_private_files_need_confirmation(client, imported, signed_in):
    signed_in("admin")
    out = BytesIO()
    Image.new("RGBA", (120, 80), (10, 10, 10, 0)).save(out, "PNG")
    logo = client.post("/api/v1/admin/media", files={"files": ("logo.png", out.getvalue(), "image/png")}).json()["uploaded"][0]["id"]
    assert save(client, "settings", "identity", logo=logo, favicon=logo).status_code == 200
    asked = act(client, "settings", "identity", "publish")
    assert asked.status_code == 428 and [m["id"] for m in asked.json()["private_media"]] == [logo]
    assert act(client, "settings", "identity", "publish", make_public=[logo]).status_code == 200
    assert live(client)["identity"]["logo"]["url"]
    assert client.delete(f"/api/v1/admin/media/{logo}").status_code == 409


def test_policy_rules(client, imported, signed_in):
    signed_in("admin")
    parts = detail(client, "legal", "terms")["data"]["parts"]
    block = parts[0]["blocks"][0]
    found = problems(save(client, "legal", "terms", parts=[{**parts[0], "blocks": [{**block, "links": [{"label": "x", "link": "/about"}]}]}]))
    assert "parts.0.blocks.0.kind" in found
    found = problems(save(client, "legal", "terms", parts=[{**parts[0], "blocks": [{**block, "kind": "links", "links": [{"label": "x", "link": "javascript:x"}]}]}]))
    assert "parts.0.blocks.0.links.0.link" in found
    assert "effective_date" in problems(save(client, "legal", "terms", effective_label="Effective date"))
    assert save(client, "legal", "terms", parts=[{**parts[0], "blocks": [{**block, "kind": "lines", "lead": ""}]}]).status_code == 200
    assert set(problems(act(client, "legal", "terms", "publish"))) >= {"parts.0.blocks.0.links", "parts.0.blocks.0.lead"}
    assert act(client, "legal", "terms", "unpublish").status_code == 200
    assert "terms" not in live(client, "legal") and "privacy-policy" in live(client, "legal")

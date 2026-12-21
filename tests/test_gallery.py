"""The gallery: the archive import (audit, dry run, duplicates, resuming, failures), albums of
1, 24 and 80 photographs, their order, cover, event, publishing, permissions, protected
photographs and website refresh. The record machinery itself is covered in test_about.py."""

import json
from datetime import date
from random import Random
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.modules.content import gallery, site
from app.modules.content.model import ContentRevision
from app.modules.media.model import MediaAsset
from scripts.import_events import import_events
from scripts.import_gallery import Log, audit, import_gallery
from scripts.importing import _pictures, load_content


PAGE = "/api/v1/admin/content/pages/gallery"
LIST = f"{PAGE}/collections/albums"
PUBLIC = "/api/v1/content/gallery"
BUILT_IN = load_content("gallery")
ALBUMS = {key: data for key, data in BUILT_IN.items() if key.startswith("albums~")}
# 24 photographs; 3 photographs; none.
CHOSEN = {"albums~47", "albums~15", "albums~19"}
GOOD = {"date": "2026-12-12", "venue": "Music Academy"}


def jpeg(seed: int, size=(40, 30)) -> bytes:
    out = BytesIO()
    Image.frombytes("RGB", size, Random(seed).randbytes(size[0] * size[1] * 3)).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def images(tmp_path):
    """The chosen albums' files. Each album's cover is a copy of its first photograph, as in
    the archive, and the 24-photo album has one photograph twice."""
    folder = tmp_path / "albums"
    seed = 0
    for key in sorted(CHOSEN):
        data = ALBUMS[key]
        for picture in _pictures([data["photos"]]):
            seed += 1
            path = folder / picture.file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(jpeg(seed))
        if data["cover"]:
            (folder / data["cover"].file).write_bytes((folder / data["photos"][0].file).read_bytes())
    photos = ALBUMS["albums~47"]["photos"]
    (folder / photos[5].file).write_bytes((folder / photos[4].file).read_bytes())
    return folder


@pytest.fixture
def imported(db, media_root, images, tmp_path):
    log = Log(tmp_path / "logs" / "gallery.jsonl")
    result = import_gallery(db, images, only=CHOSEN, log=log)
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
        response = save(client, key, **fields)
        assert response.status_code == 200, response.text
    return key


def upload(client, count, start=1000, public=True) -> list[int]:
    """Uploads `count` new photographs, several per request, as the picker does."""
    ids: list[int] = []
    for first in range(0, count, 10):
        files = [("files", (f"photo-{n}.jpg", jpeg(start + n), "image/jpeg")) for n in range(first, min(count, first + 10))]
        response = client.post("/api/v1/admin/media", files=files, data={"is_public": str(public).lower()})
        assert response.status_code in (200, 201), response.text
        ids += [item["id"] for item in response.json()["uploaded"]]
    return ids


def public_albums(client) -> list[dict]:
    return client.get(PUBLIC).json()["collections"].get("albums", [])


def album(client, slug) -> dict | None:
    return next((a for a in public_albums(client) if a["slug"] == slug), None)


# --- Import -------------------------------------------------------------------

def test_audit_and_dry_run_write_nothing(db, media_root, images):
    chosen = {key: ALBUMS[key] for key in CHOSEN}
    found = audit(db, chosen, images)
    assert (found["albums"], found["photographs"], found["covers"]) == (3, 27, 2)
    assert found["files"] == 29 and found["unique_files"] == 26  # two covers and one photograph are copies
    assert found["missing"] == [] and found["albums_in_cms"] == [] and found["already_in_library"] == 0
    assert db.scalar(select(func.count(MediaAsset.id))) == 0
    assert db.scalar(select(func.count(ContentRevision.id))) == 0


def test_import(client, imported, tmp_path):
    assert sorted(imported["imported"]) == sorted(CHOSEN) and imported["refused"] == imported["stopped"] == []
    page = client.get(PUBLIC).json()
    assert page["sections"]["grid"]["heading"] == "Moments *worth*\nframing."
    albums = page["collections"]["albums"]
    assert [a["slug"] for a in albums] == [ALBUMS[k]["slug"] for k in ("albums~47", "albums~15", "albums~19")]  # newest first

    talk = albums[0]
    assert talk["title"] == ALBUMS["albums~47"]["title"]
    assert len(talk["photos"]) == 23  # the copy is left out, once
    assert talk["cover"]["url"] == talk["photos"][0]["url"]  # the cover is the same file, stored once
    first = talk["photos"][0]
    assert client.get(first["url"]).status_code == 200 and client.get(first["thumb"]).status_code == 200
    assert first["thumb"] != first["url"] and first["width"] == 40
    assert albums[2]["photos"] == [] and albums[2]["cover"] is None
    lines = [json.loads(line) for line in (tmp_path / "logs" / "gallery.jsonl").read_text(encoding="utf-8").splitlines()]
    events = [line["event"] for line in lines]
    assert events.count("uploaded") == 26 and events.count("published") == 4 and "duplicate" in events


def test_import_again_keeps_every_admin_decision(client, db, imported, images, signed_in):
    signed_in("publisher")
    assert save(client, "albums~47", venue="Edited venue").status_code == 200
    assert act(client, "albums~15", "unpublish").status_code == 200
    assert client.delete(f"{PAGE}/sections/albums~15", params={"version": detail(client, "albums~15")["version"]}).status_code == 204
    count = lambda: (db.scalar(select(func.count(ContentRevision.id))), db.scalar(select(func.count(MediaAsset.id))))  # noqa: E731
    before = count()
    db.rollback()

    result = import_gallery(db, images, only=CHOSEN)

    assert result["imported"] == [] and sorted(result["kept"]) == sorted(CHOSEN) and count() == before
    assert detail(client, "albums~47")["data"]["venue"] == "Edited venue"
    assert len(public_albums(client)) == 2  # the deleted one stays deleted


def test_import_resumes_after_max_photos(client, db, media_root, images):
    first = import_gallery(db, images, only=CHOSEN, max_photos=10)
    db.rollback()
    assert first["stopped"] and db.scalar(select(func.count(MediaAsset.id))) == 10
    second = import_gallery(db, images, only=CHOSEN)
    db.rollback()
    assert sorted(first["imported"] + second["imported"]) == sorted(CHOSEN)
    assert db.scalar(select(func.count(MediaAsset.id))) == 26  # nothing uploaded twice


def test_a_refused_file_keeps_its_album_off_the_website(client, db, media_root, images):
    broken = ALBUMS["albums~15"]["photos"][1].file
    (images / broken).write_bytes(b"not a photograph")
    (images / ALBUMS["albums~15"]["photos"][2].file).unlink()
    result = import_gallery(db, images, only=CHOSEN)
    db.rollback()
    assert result["refused"] == ["albums~15"] and sorted(result["imported"]) == ["albums~19", "albums~47"]
    assert album(client, ALBUMS["albums~15"]["slug"]) is None

    (images / broken).write_bytes(jpeg(5000))
    again = import_gallery(db, images, only=CHOSEN)
    db.rollback()
    assert again["imported"] == ["albums~15"]
    assert len(album(client, ALBUMS["albums~15"]["slug"])["photos"]) == 2  # the missing file is left out


# --- Albums ---------------------------------------------------------------------

@pytest.mark.parametrize("count", [1, 24, 80])
def test_albums_of_any_size(client, imported, signed_in, refreshed, count):
    signed_in("publisher")
    photos = upload(client, count)
    key = add(client, f"Album of {count}", **GOOD, photos=photos, cover=photos[-1])
    assert detail(client, key)["data"]["slug"] == f"album-of-{count}"
    assert act(client, key, "publish").status_code == 200
    assert refreshed == ["/gallery"]
    shown = album(client, f"album-of-{count}")
    assert len(shown["photos"]) == count and shown["cover"]["url"] == shown["photos"][-1]["url"]
    assert all(p["thumb"] for p in shown["photos"])
    record = next(r for r in client.get(LIST).json()["records"] if r["key"] == key)
    assert record["description"] == f"12 Dec 2026 · {count} photo{'s' if count > 1 else ''} · Music Academy"


def test_album_from_draft_to_public_and_back(client, imported, signed_in, refreshed):
    signed_in("publisher")
    photos = upload(client, 3)
    key = add(client, "AdTalks 19 – Photos")
    refused = act(client, key, "publish")
    assert refused.status_code == 422
    assert {e["path"][0] for e in refused.json()["errors"]} == {"date"}
    assert album(client, "adtalks-19-photos") is None

    assert save(client, key, **GOOD, photos=photos).status_code == 200
    assert act(client, key, "publish").status_code == 200
    urls = [p["url"] for p in album(client, "adtalks-19-photos")["photos"]]

    # A new order is a draft until it is published.
    assert save(client, key, photos=photos[::-1]).status_code == 200
    assert [p["url"] for p in album(client, "adtalks-19-photos")["photos"]] == urls
    preview = next(a for a in client.get(f"{PAGE}/preview").json()["collections"]["albums"] if a["slug"] == "adtalks-19-photos")
    assert len(preview["photos"]) == 3
    assert act(client, key, "publish").status_code == 200
    assert [p["url"] for p in album(client, "adtalks-19-photos")["photos"]] == urls[::-1]

    restored = act(client, key, "revisions/2/restore")
    assert restored.status_code == 200 and restored.json()["data"]["photos"] == photos
    assert act(client, key, "unpublish").status_code == 200
    assert album(client, "adtalks-19-photos") is None
    assert client.delete(f"{PAGE}/sections/{key}", params={"version": detail(client, key)["version"]}).status_code == 204


def test_photo_lists_refuse_copies_and_overflow(client, imported, signed_in):
    signed_in("editor")
    photos = upload(client, 2, public=False)
    key = add(client, "Copies")
    refused = save(client, key, photos=[photos[0], photos[1], photos[0]])
    assert refused.status_code == 422 and refused.json()["errors"][0]["message"] == "A file is in the list twice"
    assert save(client, key, photos=list(range(1, 503))).status_code == 422


def test_homepage_albums_need_a_cover(client, imported, signed_in):
    signed_in("publisher")
    key = add(client, "No cover", **GOOD, on_homepage=True, photos=upload(client, 1))
    refused = act(client, key, "publish")
    assert refused.status_code == 422 and refused.json()["errors"][0]["path"] == ["cover"]
    listing = client.get(LIST).json()
    assert [f["id"] for f in listing["filters"]] == ["photos", "homepage"]
    assert next(r for r in listing["records"] if r["key"] == key)["facts"]["homepage"] == "yes"


def test_duplicate_slugs(client, imported, signed_in):
    signed_in("publisher")
    taken = ALBUMS["albums~47"]["slug"]
    key = add(client, "Copy", slug=taken, **GOOD)
    refused = act(client, key, "publish")
    assert refused.status_code == 422 and refused.json()["errors"][0]["path"] == ["slug"]


def test_albums_keep_their_date_order(client, imported, signed_in):
    signed_in("publisher")
    seen = [record["key"] for record in client.get(LIST).json()["records"]]
    assert client.put(f"{LIST}/order", json={"seen": seen, "order": seen[::-1]}).status_code == 409


def test_event_link(client, db, imported, signed_in, tmp_path):
    folder = tmp_path / "posters"
    folder.mkdir()
    events = load_content("events")
    for number, picture in enumerate(_pictures(list(events.values()))):
        Image.new("RGB", (20, 20), (number % 256, 9, 9)).save(folder / picture.file)
    import_events(db, folder)
    db.rollback()

    signed_in("publisher")
    field = next(f for f in detail(client, "albums~47")["fields"] if f["name"] == "event")
    assert field["type"] == "record" and (field["page"], field["collection"]) == ("events", "events")
    assert save(client, "albums~47", event="124").status_code == 200
    assert save(client, "albums~47", event="../x").status_code == 422
    assert act(client, "albums~47", "publish").status_code == 200
    assert album(client, ALBUMS["albums~47"]["slug"])["event"] == "124"


# --- Permissions, photographs, refresh ----------------------------------------

def test_editors_never_change_the_website(client, imported, signed_in, refreshed):
    signed_in("editor")
    before = client.get(PUBLIC).json()
    key = add(client, "Editor's album", **GOOD)
    assert act(client, key, "publish").status_code == 403
    assert act(client, "albums~47", "unpublish").status_code == 403
    assert save(client, "albums~47", title="Changed by an editor").status_code == 200
    assert client.get(PUBLIC).json() == before and refreshed == []


def test_albums_need_a_session(client, imported):
    assert client.get(LIST).status_code == 401
    assert client.post(f"{LIST}/records", json={"data": {"title": "x"}}).status_code == 401
    assert client.get(f"{PAGE}/preview").status_code == 401


def test_albums_are_private_without_the_grid(client, imported, signed_in):
    signed_in("publisher")
    assert act(client, "grid", "unpublish").status_code == 200
    assert public_albums(client) == []


def test_photographs_are_protected_and_private_ones_need_confirmation(client, imported, signed_in):
    signed_in("publisher")
    photo = detail(client, "albums~47")["data"]["photos"][3]
    usages = client.get(f"/api/v1/admin/media/{photo}").json()["usages"]
    assert usages and usages[0]["label"] == "Gallery"
    assert client.delete(f"/api/v1/admin/media/{photo}").status_code == 409

    private = upload(client, 2, start=3000, public=False)
    photos = detail(client, "albums~47")["data"]["photos"]
    assert save(client, "albums~47", photos=[*photos, *private]).status_code == 200
    asked = act(client, "albums~47", "publish")
    assert asked.status_code == 428 and sorted(m["id"] for m in asked.json()["private_media"]) == sorted(private)
    assert act(client, "albums~47", "publish", make_public=private).status_code == 200
    assert len(album(client, ALBUMS["albums~47"]["slug"])["photos"]) == 25

    # A photograph taken out of every album can be deleted again.
    assert save(client, "albums~47", photos=photos).status_code == 200
    assert act(client, "albums~47", "publish").status_code == 200
    assert client.delete(f"/api/v1/admin/media/{private[0]}").status_code == 204


# --- Gallery period (Site settings) -------------------------------------------

SETTINGS = "/api/v1/admin/content/pages/settings/sections/gallery-period"


def set_period(client, action="publish", **data):
    version = client.get(SETTINGS).json()["version"]
    saved = client.put(SETTINGS, json={"version": version, "data": data})
    assert saved.status_code == 200, saved.text
    if action:
        done = client.post(f"{SETTINGS}/{action}", json={"version": saved.json()["version"]})
        assert done.status_code == 200, done.text


@pytest.mark.parametrize(
    ("today", "years", "first"),
    [("2026-12-18", 2, "2024-12-18"), ("2028-02-29", 2, "2026-02-28"), ("2028-02-29", 4, "2024-02-29")],
)
def test_the_first_day_of_the_period(today, years, first):
    assert gallery.oldest_shown(date.fromisoformat(today), years) == date.fromisoformat(first)


def test_gallery_period(client, db, imported, signed_in, refreshed, monkeypatch):
    monkeypatch.setattr(gallery, "_club_today", lambda: date(2026, 12, 18))
    signed_in("admin")
    for day in ("2024-12-17", "2024-12-18", "2026-12-01"):
        key = add(client, f"Album {day}", date=day, venue="Music Academy")
        assert act(client, key, "publish").status_code == 200
    everything = [a["slug"] for a in public_albums(client)]
    assert len(everything) == 6
    files = db.scalar(select(func.count(MediaAsset.id)))

    # Off until it is switched on: never saved, saved as a draft, and published while off
    assert client.get(SETTINGS).json()["data"] == {"hide_older": False, "years": "2"}
    set_period(client, action=None, hide_older=True, years="2")
    assert len(public_albums(client)) == 6
    set_period(client, hide_older=False, years="2")
    assert [a["slug"] for a in public_albums(client)] == everything

    # On: older albums leave the public API, to the day
    set_period(client, hide_older=True, years="2")
    assert refreshed[-1] == "/"  # the settings page tells the website
    assert [a["slug"] for a in public_albums(client)] == ["album-2026-12-01", "album-2024-12-18"]
    set_period(client, hide_older=True, years="3")
    assert len(public_albums(client)) == 3 + sum(ALBUMS[k]["date"] >= "2023-12-18" for k in CHOSEN)

    # Administrators still see, preview and edit every album; their files cannot be deleted
    set_period(client, hide_older=True, years="1")
    assert len(public_albums(client)) == 1
    listed = client.get(LIST).json()
    assert listed["total"] == listed["published"] == 6
    assert len(client.get(f"{PAGE}/preview").json()["collections"]["albums"]) == 6
    old = detail(client, "albums~47")
    assert len(old["data"]["photos"]) > 0 and save(client, "albums~47", venue="Edited").status_code == 200
    db.rollback()
    assert db.scalar(select(func.count(MediaAsset.id))) == files
    assert client.delete(f"/api/v1/admin/media/{old['data']['photos'][0]}").status_code == 409

    # Off again, or taken down: every album is back
    set_period(client, hide_older=False, years="1")
    assert len(public_albums(client)) == 6
    set_period(client, hide_older=True, years="1")
    assert client.post(f"{SETTINGS}/unpublish", json={"version": client.get(SETTINGS).json()["version"]}).status_code == 200
    assert len(public_albums(client)) == 6


def test_gallery_period_rules(client, db, signed_in):
    signed_in("admin")
    for years in ("0", "51", "two", "-1", "2.5"):
        assert client.put(SETTINGS, json={"version": 0, "data": {"hide_older": True, "years": years}}).status_code == 422, years
    set_period(client, action=None, hide_older=True, years="")
    version = client.get(SETTINGS).json()["version"]
    assert client.post(f"{SETTINGS}/publish", json={"version": version}).status_code == 422  # needs a number of years
    for role in ("publisher", "editor"):
        signed_in(role)
        assert client.put(SETTINGS, json={"version": version, "data": {"hide_older": False, "years": "2"}}).status_code == 403

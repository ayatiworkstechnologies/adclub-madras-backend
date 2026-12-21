import hashlib
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

import pytest
from alembic import command
from PIL import Image, PngImagePlugin
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, TextStringObject
from sqlalchemy import BigInteger, Column, ForeignKey, String, Table, func, inspect, select

from app.core.config import settings
from app.db.base import Base
from app.db.session import engine
from app.modules.audit.model import AuditLog
from app.modules.media import references
from app.modules.media.model import MediaAsset
from app.modules.media.schemas import MediaUsage
from app.modules.media.storage import LocalDiskStorage


MEDIA = "/api/v1/admin/media"

pytestmark = pytest.mark.usefixtures("media_root")


def png(size=(60, 40), color=(254, 201, 2), mode="RGB", **save) -> bytes:
    out = BytesIO()
    Image.new(mode, size, color).save(out, "PNG", **save)
    return out.getvalue()


def jpeg(size=(60, 40), mode="RGB", **save) -> bytes:
    out = BytesIO()
    Image.effect_noise(size, 60).convert(mode).save(out, "JPEG", **save)
    return out.getvalue()


def pdf(change=None, password=None) -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    if change:
        change(writer)
    if password:
        writer.encrypt(password)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def stored(root) -> list[str]:
    return sorted(p.name for p in root.rglob("*") if p.is_file()) if root.exists() else []


@pytest.fixture
def send(client):
    def do_send(*files, **data):
        return client.post(MEDIA, files=[("files", f) for f in files], data=data)

    return do_send


@pytest.fixture
def as_role(make_user, login):
    def sign_in(role):
        user = make_user(role, email=f"{role}@example.com")
        assert login(f"{role}@example.com").status_code == 200
        return user

    return sign_in


def upload_one(send, data=None, name="poster.png", mime="image/png", **form) -> dict:
    response = send((name, data if data is not None else png(), mime), **form)
    assert response.status_code == 201, response.text
    return response.json()["uploaded"][0]


# --- Upload ----------------------------------------------------------------

def test_upload_keeps_the_original_and_makes_copies(client, send, as_role, db, media_root):
    user = as_role("editor")
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", "private note")
    exif = Image.Exif()
    exif[0x010E] = "secret location"
    data = png((3000, 1500), pnginfo=info, exif=exif) + b"trailing payload"

    item = upload_one(send, data, "Hero Banner.png")
    assert (item["kind"], item["title"], item["original_name"]) == ("image", "Hero Banner", "Hero Banner.png")
    assert (item["width"], item["height"], item["web_width"], item["web_height"]) == (3000, 1500, 2560, 1280)
    assert item["uploaded_by"] == "Test User" and item["is_public"] is False and item["public_url"] is None

    asset = db.get(MediaAsset, item["id"])
    assert asset.checksum == hashlib.sha256(data).hexdigest() and asset.uploaded_by == user.id
    assert stored(media_root) == sorted(f"{asset.public_id}{s}.png" for s in ("", "_web", "_thumb"))
    assert "Hero" not in "".join(stored(media_root))

    assert client.get(item["original_url"]).content == data
    web = client.get(item["preview_url"])
    assert web.headers["content-type"] == "image/png" and web.headers["x-content-type-options"] == "nosniff"
    for secret in (b"private note", b"secret location", b"trailing payload"):
        assert secret in data and secret not in web.content
    with Image.open(BytesIO(client.get(item["thumb_url"]).content)) as thumb:
        assert thumb.size == (480, 240)


@pytest.mark.parametrize(
    ("mode", "color"), [("RGBA", (1, 2, 3, 0)), ("P", 5), ("1", 1), ("L", 9), ("LA", (9, 0)), ("I;16", 40_000)]
)
def test_every_png_mode_is_accepted(client, send, as_role, mode, color):
    as_role("editor")
    item = upload_one(send, png((2600, 100), color, mode))
    with Image.open(BytesIO(client.get(item["preview_url"]).content)) as web:
        assert web.size == (2560, 98)
        if mode in ("RGBA", "LA"):
            assert web.convert("RGBA").getpixel((5, 5))[3] == 0


def test_jpeg_photographs(client, send, as_role, db, media_root):
    as_role("publisher")
    exif = Image.Exif()
    exif[0x0112] = 6  # stored sideways
    exif[0x010E] = "secret location"
    data = jpeg((3000, 1500), exif=exif, comment=b"private note")

    item = upload_one(send, data, "Maddys night.JPEG", "image/jpeg", is_public="true")
    assert (item["kind"], item["mime_type"]) == ("image", "image/jpeg")
    assert (item["width"], item["height"], item["web_width"], item["web_height"]) == (1500, 3000, 1280, 2560)
    public_id = db.get(MediaAsset, item["id"]).public_id
    assert stored(media_root) == sorted(f"{public_id}{s}.jpg" for s in ("", "_web", "_thumb"))
    assert client.get(item["original_url"]).content == data

    web = client.get(item["public_url"])
    assert web.headers["content-type"] == "image/jpeg" and len(web.content) < len(data)
    for secret in (b"secret location", b"private note"):
        assert secret in data and secret not in web.content
    with Image.open(BytesIO(web.content)) as image:
        assert (image.format, image.size, dict(image.getexif())) == ("JPEG", (1280, 2560), {})
    assert client.delete(f"{MEDIA}/{item['id']}").status_code == 204 and stored(media_root) == []


@pytest.mark.parametrize("mode", ["L", "CMYK"])
def test_other_jpeg_colour_modes(client, send, as_role, mode):
    as_role("editor")
    item = upload_one(send, jpeg(mode=mode), "a.jpg", "image/jpeg")
    with Image.open(BytesIO(client.get(item["preview_url"]).content)) as web:
        assert web.mode == ("RGB" if mode == "CMYK" else mode)


def test_copy_of_a_small_image_is_lossless(client, send, as_role):
    as_role("editor")
    source = Image.effect_noise((90, 70), 80).convert("RGB")
    out = BytesIO()
    source.save(out, "PNG")
    item = upload_one(send, out.getvalue())
    with Image.open(BytesIO(client.get(item["preview_url"]).content)) as web:
        assert web.tobytes() == source.tobytes()


def test_several_files_are_judged_separately(send, as_role, db, media_root):
    as_role("editor")
    response = send(("a.png", png(), "image/png"), ("b.png", b"no", "image/png"), ("c.pdf", pdf(), "application/pdf"))
    assert response.status_code == 201
    body = response.json()
    assert [i["original_name"] for i in body["uploaded"]] == ["a.png", "c.pdf"]
    assert [r["filename"] for r in body["rejected"]] == ["b.png"]
    assert body["uploaded"][1]["thumb_url"] is None
    assert len(stored(media_root)) == 4


def test_too_many_files_or_none(send, client, as_role):
    as_role("editor")
    assert send(*[(f"{i}.png", png(), "image/png") for i in range(11)]).status_code == 400
    assert client.post(MEDIA, data={"is_public": "false"}).status_code == 400


def _script(w):
    w._root_object[NameObject("/OpenAction")] = DictionaryObject(
        {NameObject("/S"): NameObject("/JavaScript"), NameObject("/JS"): TextStringObject("app.alert(1)")}
    )


def _hidden_script(w):
    """The action type sits behind a reference, so a plain text search misses it."""
    kind = w._add_object(NameObject("/Launch"))
    w._root_object[NameObject("/OpenAction")] = DictionaryObject({NameObject("/S"): kind})


def _page_script(w):
    w.pages[0][NameObject("/AA")] = DictionaryObject(
        {NameObject("/O"): DictionaryObject({NameObject("/S"): NameObject("/JavaScript"), NameObject("/JS"): TextStringObject("x")})}
    )


INVALID = {
    "svg": ("x.svg", b"<svg onload='alert(1)'/>", "image/svg+xml", "Only PNG"),
    "gif": ("x.gif", b"GIF89a", "image/gif", "Only PNG"),
    "damaged jpeg": ("x.jpg", b"\xff\xd8\xff" + b"0" * 60, "image/jpeg", "damaged"),
    "truncated jpeg": ("x.jpeg", jpeg((400, 400))[:-400], "image/jpeg", "damaged"),
    "png named jpg": ("x.jpg", png(), "image/jpeg", "not a valid JPEG"),
    "jpeg named png": ("x.png", jpeg(), "image/png", "not a valid PNG"),
    "double extension": ("x.png.exe", png(), "image/png", "Only PNG"),
    "no extension": ("png", png(), "image/png", "Only PNG"),
    "executable as png": ("x.png", b"MZ\x90\x00" * 50, "image/png", "not a valid PNG"),
    "html as pdf": ("x.pdf", b"<html><script>", "application/pdf", "not a valid PDF"),
    "wrong declared type": ("x.png", png(), "text/html", "not a valid PNG"),
    "pdf named png": ("x.png", pdf(), "image/png", "not a valid PNG"),
    "empty": ("x.png", b"", "image/png", "empty"),
    "truncated png": ("x.png", png((400, 400), mode="RGB")[:-40], "image/png", "damaged"),
    "signature only": ("x.png", b"\x89PNG\r\n\x1a\n" + b"0" * 60, "image/png", "damaged"),
    "damaged pdf": ("x.pdf", b"%PDF-1.7 nothing", "application/pdf", "damaged"),
    "encrypted pdf": ("x.pdf", pdf(password="x"), "application/pdf", "Password"),
    "pdf script": ("x.pdf", pdf(_script), "application/pdf", "scripts"),
    "pdf page script": ("x.pdf", pdf(_page_script), "application/pdf", "scripts"),
    "pdf indirect launch": ("x.pdf", pdf(_hidden_script), "application/pdf", "scripts"),
    "pdf attachment": ("x.pdf", pdf(lambda w: w.add_attachment("a.exe", b"MZ")), "application/pdf", "scripts"),
}


@pytest.mark.parametrize("case", INVALID)
def test_invalid_files_leave_nothing_behind(send, as_role, db, media_root, case):
    as_role("super_admin")
    name, data, mime, reason = INVALID[case]
    response = send((name, data, mime))
    assert response.status_code == 422
    assert reason in response.json()["rejected"][0]["reason"]
    assert stored(media_root) == [] and db.scalar(select(func.count()).select_from(MediaAsset)) == 0


def test_animated_png_is_refused(send, as_role):
    as_role("editor")
    out = BytesIO()
    Image.new("RGB", (9, 9)).save(out, "PNG", save_all=True, append_images=[Image.new("RGB", (9, 9), "red")])
    assert "Animated" in send(("a.png", out.getvalue(), "image/png")).json()["rejected"][0]["reason"]


def test_size_and_dimension_limits(send, client, as_role, monkeypatch):
    as_role("editor")
    monkeypatch.setattr(settings, "MEDIA_MAX_IMAGE_MB", 1)
    over = png() + b"0" * 1024 * 1024
    assert "larger than 1 MB" in send(("a.png", over, "image/png")).json()["rejected"][0]["reason"]

    monkeypatch.setattr(settings, "MEDIA_MAX_IMAGE_SIDE", 100)
    assert "too large" in send(("a.png", png((101, 5)), "image/png")).json()["rejected"][0]["reason"]
    monkeypatch.setattr(settings, "MEDIA_MAX_IMAGE_SIDE", 10_000)
    monkeypatch.setattr(settings, "MEDIA_MAX_IMAGE_MEGAPIXELS", 1)
    assert "too large" in send(("a.png", png((1001, 1000)), "image/png")).json()["rejected"][0]["reason"]
    # Far over the limit, where Pillow itself objects first
    assert "too large" in send(("a.png", png((20_000, 10_000), 0, "1"), "image/png")).json()["rejected"][0]["reason"]


def test_oversized_requests_are_cut_off(client, as_role):
    as_role("editor")
    size = settings.max_request_bytes + 1
    assert client.post(MEDIA, content=b"0" * size).status_code == 413

    def stream():  # no Content-Length
        for _ in range(size // 1_000_000 + 2):
            yield b"0" * 1_000_000

    headers = {"Content-Type": "multipart/form-data; boundary=x"}
    assert client.post(MEDIA, content=stream(), headers=headers).status_code in (400, 413)
    body = (b"--x\r\nContent-Disposition: form-data; name=\"files\"; filename=\"a.png\"\r\n\r\n" + b"0" * size,)
    assert client.post(MEDIA, content=iter(body), headers=headers).status_code == 413


def test_file_names_cannot_escape_the_media_folder(send, client, as_role, media_root):
    as_role("editor")
    item = upload_one(send, name="..\\..\\evil\r\nX-Bad: 1.png")
    assert "\\" not in item["original_name"] and "\n" not in item["original_name"]
    assert upload_one(send, png((5, 5)), "/etc/passwd/../x.png")["original_name"] == "x.png"
    assert len(upload_one(send, png((6, 5)), "é" * 400 + ".png")["original_name"]) == 255
    assert len([p for p in media_root.parent.rglob("*.png")]) == len(stored(media_root)) == 9
    assert "x-bad" not in client.get(item["preview_url"]).headers


@pytest.mark.parametrize("key", ["../x.png", "/etc/passwd", "2026/12/../../x.png", "C:\\x.png", "2026/12/" + "a" * 32 + ".exe", ""])
def test_storage_refuses_unexpected_keys(tmp_path, key):
    storage = LocalDiskStorage(tmp_path)
    for action in (storage.open, storage.delete, lambda k: storage.save(k, b"")):
        with pytest.raises(ValueError):
            action(key)


def test_duplicates_point_to_the_existing_file(send, as_role, media_root):
    as_role("editor")
    first = upload_one(send)
    rejected = send(("again.png", png(), "image/png")).json()["rejected"][0]
    assert rejected["existing_id"] == first["id"] and "poster" in rejected["reason"]
    assert len(stored(media_root)) == 3


def test_same_file_uploaded_at_the_same_moment(client, as_role, db, media_root):
    as_role("editor")
    data = png((900, 900))
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda _: client.post(MEDIA, files=[("files", ("a.png", data, "image/png"))]).status_code, range(4)))
    assert sorted(codes) == [201, 422, 422, 422]
    assert len(stored(media_root)) == 3


def test_storage_path_check(tmp_path, monkeypatch):
    storage = LocalDiskStorage(tmp_path)
    key = f"2026/12/{'a' * 32}.png"
    real = Path.resolve
    # Windows may answer like this while another thread creates the folder.
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: Path("\\\\?\\" + str(real(self))))
    storage.save(key, b"x")
    assert (tmp_path / key).read_bytes() == b"x"
    # A path that really leads elsewhere is still refused.
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: tmp_path.parent / "elsewhere.png")
    with pytest.raises(ValueError):
        storage.save(key, b"x")


def test_failed_save_cleans_up(send, client, as_role, db, media_root, monkeypatch):
    as_role("editor")
    real = LocalDiskStorage.save

    def fail_on_thumb(self, key, data):
        if "_thumb" in key:
            raise OSError("disk full")
        real(self, key, data)

    monkeypatch.setattr(LocalDiskStorage, "save", fail_on_thumb)
    with pytest.raises(OSError):
        send(("a.png", png(), "image/png"))
    assert stored(media_root) == [] and db.scalar(select(func.count()).select_from(MediaAsset)) == 0


# --- Permissions -----------------------------------------------------------

@pytest.mark.parametrize(
    ("role", "publishes", "deletes"),
    [("editor", False, False), ("publisher", True, True), ("admin", True, True), ("super_admin", True, True)],
)
def test_role_rules(client, send, as_role, role, publishes, deletes):
    as_role(role)
    item = upload_one(send)
    assert client.patch(f"{MEDIA}/{item['id']}", json={"alt": "x"}).status_code == 200
    assert client.put(f"{MEDIA}/{item['id']}/visibility", json={"is_public": True}).status_code == (200 if publishes else 403)
    response = send(("b.png", png((7, 7)), "image/png"), is_public="true")
    assert response.status_code == (201 if publishes else 403)
    if publishes:
        assert response.json()["uploaded"][0]["public_url"]
        assert client.put(f"{MEDIA}/{item['id']}/visibility", json={"is_public": False}).status_code == 200
    assert client.delete(f"{MEDIA}/{item['id']}").status_code == (204 if deletes else 403)


def test_cross_site_upload_is_refused(client, as_role):
    as_role("editor")
    response = client.post(MEDIA, files=[("files", ("a.png", png(), "image/png"))], headers={"Origin": "https://evil.example"})
    assert response.status_code == 403


# --- Listing ---------------------------------------------------------------

def test_paging_search_filters_and_sorting(client, send, as_role):
    as_role("publisher")
    for i in range(5):
        upload_one(send, png((10 + i, 10)), f"photo {i}.png")
    upload_one(send, pdf(), "Rules 100%.pdf", "application/pdf", is_public="true")

    def names(**params):
        body = client.get(MEDIA, params=params).json()
        return body["total"], [i["title"] for i in body["items"]]

    assert names(page_size=4) == (6, ["Rules 100%", "photo 4", "photo 3", "photo 2"])
    assert names(page_size=4, page=2) == (6, ["photo 1", "photo 0"])
    assert names(page=9) == (6, [])
    assert names(sort="oldest", page_size=1) == (6, ["photo 0"])
    assert names(sort="name", page_size=1) == (6, ["photo 0"])
    assert names(sort="largest", page_size=1) == (6, ["Rules 100%"])
    assert names(search=" PHOTO 3 ") == (1, ["photo 3"])
    assert names(search="%") == (1, ["Rules 100%"]) and names(search="_") == (0, [])
    assert names(kind="document") == (1, ["Rules 100%"]) and names(is_public=False)[0] == 5
    assert names(kind="image", is_public=True) == (0, [])
    for bad in ({"page": 0}, {"page_size": 101}, {"kind": "video"}, {"sort": "x"}):
        assert client.get(MEDIA, params=bad).status_code == 422


def test_limits(client, as_role):
    as_role("editor")
    assert client.get(f"{MEDIA}/limits").json() == {
        "max_image_bytes": 20 * 1024 * 1024, "max_document_bytes": 20 * 1024 * 1024, "max_files_per_upload": 10,
    }


# --- Editing and activity --------------------------------------------------

def test_metadata_updates_and_activity(client, send, as_role, db):
    user = as_role("publisher")
    item = upload_one(send)
    url = f"{MEDIA}/{item['id']}"

    body = client.patch(url, json={"title": "  Maddys 2026 ", "alt": "Winners on stage"}).json()
    assert (body["title"], body["alt"], body["usages"]) == ("Maddys 2026", "Winners on stage", [])
    assert client.patch(url, json={"alt": ""}).json()["title"] == "Maddys 2026"
    assert client.patch(url, json={"alt": ""}).status_code == 200  # no change, no entry
    for bad in ({"title": " "}, {"title": None}, {"alt": "x" * 501}, {"checksum": "x"}, {"is_public": True}):
        assert client.patch(url, json=bad).status_code == 422
    client.put(f"{url}/visibility", json={"is_public": True})
    client.put(f"{url}/visibility", json={"is_public": True})
    client.put(f"{url}/visibility", json={"is_public": False})
    assert client.delete(url).status_code == 204

    log = list(db.scalars(select(AuditLog).order_by(AuditLog.id)))
    assert [e.action for e in log] == [
        "media.uploaded", "media.updated", "media.updated", "media.made_public", "media.made_private", "media.deleted",
    ]
    assert {(e.user_id, e.entity_type, e.entity_id) for e in log} == {(user.id, "media", item["id"])}
    assert log[1].changes == {"title": ["poster", "Maddys 2026"], "alt": ["", "Winners on stage"]}


# --- Public access ---------------------------------------------------------

def test_only_public_assets_are_served(client, send, as_role, db):
    as_role("publisher")
    item = upload_one(send)
    public_id = db.get(MediaAsset, item["id"]).public_id
    visibility = f"{MEDIA}/{item['id']}/visibility"
    base = f"/api/v1/media/{public_id}"
    assert client.get(f"{base}/web").status_code == 404  # private, even for the uploader

    url = client.put(visibility, json={"is_public": True}).json()["public_url"]
    assert url == f"{base}/web"
    client.post("/api/v1/auth/logout")

    response = client.get(url)
    assert response.status_code == 200 and response.headers["content-type"] == "image/png"
    assert client.get(url, headers={"If-None-Match": response.headers["etag"]}).status_code == 304
    assert client.get(f"{base}/thumb").status_code == 200
    assert client.get(f"{base}/original").status_code == 404
    assert client.get(item["preview_url"]).status_code == 401
    for bad in ("/api/v1/media/..%2f..%2f.env/web", f"/api/v1/media/{'0' * 32}/web", f"/api/v1/media/{item['id']}/web", f"{base}/..%2f.env"):
        assert client.get(bad).status_code in (404, 422)

    client.post("/api/v1/auth/login", json={"email": "publisher@example.com", "password": "correct-horse-battery"})
    client.put(visibility, json={"is_public": False})
    assert client.get(url).status_code == 404


def test_public_document(client, send, as_role):
    as_role("publisher")
    data = pdf()
    item = upload_one(send, data, "Août “news”.pdf", "application/pdf", is_public="true")
    response = client.get(item["public_url"])
    assert response.content == data and response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline; filename*=UTF-8''Ao%C3%BBt")
    assert client.get(item["public_url"].replace("/web", "/thumb")).status_code == 404


# --- Deletion protection ---------------------------------------------------

def test_delete_removes_files(client, send, as_role, media_root):
    as_role("publisher")
    item = upload_one(send)
    assert client.delete(f"{MEDIA}/{item['id']}").status_code == 204
    assert stored(media_root) == []
    for call in (client.delete, client.get):
        assert call(f"{MEDIA}/{item['id']}").status_code == 404


@pytest.fixture
def posters():
    """Stands in for a future CMS table with a media column."""
    table = Table(
        "test_posters", Base.metadata,
        Column("id", BigInteger, primary_key=True),
        Column("title", String(50)),
        Column("media_id", ForeignKey("media_assets.id"), info={"media_label": "Event poster"}),
    )
    table.create(engine)
    yield table
    table.drop(engine)
    Base.metadata.remove(table)


def test_foreign_keys_protect_assets(client, send, as_role, db, posters, media_root, monkeypatch):
    as_role("publisher")
    item = upload_one(send, is_public="true")
    url = f"{MEDIA}/{item['id']}"
    db.execute(posters.insert().values(title="Ad Talks", media_id=item["id"]))
    db.commit()

    assert client.get(url).json()["usages"] == [{"label": "Event poster", "name": "Ad Talks"}]
    for response in (client.delete(url), client.put(f"{url}/visibility", json={"is_public": False})):
        assert response.status_code == 409 and "Event poster: Ad Talks" in response.json()["detail"]
    assert client.get(item["public_url"]).status_code == 200

    # A reference saved between the check and the delete is stopped by the database.
    monkeypatch.setattr("app.modules.media.service.find_usages", lambda db, asset_id: [])
    assert client.delete(url).status_code == 409
    assert len(stored(media_root)) == 3
    monkeypatch.undo()

    db.execute(posters.delete())
    db.commit()


def test_registered_finders_protect_assets(client, send, as_role, monkeypatch):
    as_role("publisher")
    item = upload_one(send)
    monkeypatch.setattr(references, "_finders", [])

    @references.register_usage_finder
    def find(db, asset_id):
        return [MediaUsage(label="Homepage hero", name=None)] if asset_id == item["id"] else []

    response = client.delete(f"{MEDIA}/{item['id']}")
    assert response.status_code == 409 and "Homepage hero" in response.json()["detail"]


def test_migration_reverses_cleanly(database):
    new = {"media_assets", "audit_logs"}
    command.downgrade(database, "45195c750f0e")
    assert not new & set(inspect(engine).get_table_names())
    command.upgrade(database, "head")
    assert new <= set(inspect(engine).get_table_names())

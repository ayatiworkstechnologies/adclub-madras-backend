"""WebP in the media library: checked like PNG and JPEG, kept as sent, with WebP copies for the
website and a JPEG of the web copy for link previews."""

from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.core.config import settings
from app.modules.audit.model import AuditLog
from app.modules.media.model import MediaAsset
from tests.test_media import MEDIA, as_role, jpeg, pdf, png, send, stored, upload_one  # noqa: F401 (fixtures)


pytestmark = pytest.mark.usefixtures("media_root")


def webp(size=(60, 40), color=(254, 201, 2), mode="RGB", **save) -> bytes:
    out = BytesIO()
    image = Image.effect_noise(size, 60).convert(mode) if color is None else Image.new(mode, size, color)
    image.save(out, "WEBP", **save)
    return out.getvalue()


def opened(response) -> Image.Image:
    image = Image.open(BytesIO(response.content))
    image.load()
    return image


def public_base(db, item) -> str:
    return f"/api/v1/media/{db.get(MediaAsset, item['id']).public_id}"


def test_photograph(client, send, as_role, db, media_root):
    as_role("publisher")
    data = webp((3000, 1500), None, quality=80)
    item = upload_one(send, data, "Stage.webp", "image/webp", is_public="true")
    assert (item["kind"], item["mime_type"], item["width"], item["height"]) == ("image", "image/webp", 3000, 1500)
    assert (item["web_width"], item["web_height"]) == (2560, 1280)

    public_id = db.get(MediaAsset, item["id"]).public_id
    assert stored(media_root) == sorted(
        [f"{public_id}.webp", f"{public_id}_web.webp", f"{public_id}_thumb.webp", f"{public_id}_share.jpg"]
    )
    assert client.get(item["original_url"]).content == data  # the upload is kept as sent

    web = client.get(item["public_url"])
    assert web.headers["content-type"] == "image/webp" and opened(web).format == "WEBP"
    assert opened(web).size == (2560, 1280)
    assert opened(client.get(item["thumb_url"])).size == (480, 240)

    share = client.get(item["public_url"].replace("/web", "/share"))
    assert share.headers["content-type"] == "image/jpeg"
    assert (opened(share).format, opened(share).size) == ("JPEG", (2560, 1280))
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "media.uploaded")) == 1


def test_transparent_artwork_stays_transparent_and_lossless(client, send, as_role, db):
    as_role("publisher")
    source = Image.new("RGBA", (50, 30), (0, 0, 0, 0))
    source.paste((22, 137, 97, 255), (10, 5, 40, 25))
    out = BytesIO()
    source.save(out, "WEBP", lossless=True)
    item = upload_one(send, out.getvalue(), "badge.webp", "image/webp", is_public="true")

    web = opened(client.get(item["public_url"]))
    assert web.mode == "RGBA" and web.tobytes() == source.tobytes()  # lossless, alpha kept
    assert opened(client.get(item["thumb_url"])).mode == "RGBA"

    share = opened(client.get(item["public_url"].replace("/web", "/share")))
    assert share.mode == "RGB" and min(share.getpixel((0, 0))) > 240  # transparency on white
    assert all(abs(a - b) < 12 for a, b in zip(share.getpixel((25, 15)), (22, 137, 97), strict=True))


def test_animated_webp_is_refused(send, as_role, db, media_root):
    as_role("editor")
    out = BytesIO()
    Image.new("RGB", (9, 9)).save(out, "WEBP", save_all=True, append_images=[Image.new("RGB", (9, 9), "red")])
    assert "Animated WebP" in send(("a.webp", out.getvalue(), "image/webp")).json()["rejected"][0]["reason"]
    assert stored(media_root) == [] and db.scalar(select(func.count()).select_from(MediaAsset)) == 0


@pytest.mark.parametrize(
    ("name", "data", "mime", "reason"),
    [
        ("x.webp", webp((400, 400), None)[:-300], "image/webp", "damaged"),
        ("x.webp", b"RIFF\x20\x00\x00\x00WEBPVP8 " + b"0" * 60, "image/webp", "damaged"),
        ("x.webp", png(), "image/webp", "not a valid WebP"),
        ("x.webp", jpeg(), "image/webp", "not a valid WebP"),
        ("x.webp", b"RIFF\x20\x00\x00\x00WAVEfmt " + b"0" * 60, "image/webp", "not a valid WebP"),
        ("x.png", webp(), "image/png", "not a valid PNG"),
        ("x.jpg", webp(), "image/jpeg", "not a valid JPEG"),
        ("x.webp", webp(), "image/png", "not a valid WebP"),
        ("x.webp", webp(), "", "not a valid WebP"),
        ("x.webp", b"", "image/webp", "empty"),
    ],
    ids=["truncated", "damaged", "png named webp", "jpeg named webp", "riff audio", "webp named png",
         "webp named jpg", "wrong declared type", "no declared type", "empty"],
)
def test_bad_webp_files_leave_nothing_behind(send, as_role, db, media_root, name, data, mime, reason):
    as_role("editor")
    response = send((name, data, mime))
    assert response.status_code == 422
    assert reason in response.json()["rejected"][0]["reason"]
    assert stored(media_root) == [] and db.scalar(select(func.count()).select_from(MediaAsset)) == 0


def test_size_and_dimension_limits(send, as_role, monkeypatch):
    as_role("editor")
    monkeypatch.setattr(settings, "MEDIA_MAX_IMAGE_MB", 1)
    over = webp() + b"0" * 1024 * 1024
    assert "larger than 1 MB" in send(("a.webp", over, "image/webp")).json()["rejected"][0]["reason"]
    monkeypatch.setattr(settings, "MEDIA_MAX_IMAGE_SIDE", 100)
    assert "too large" in send(("a.webp", webp((101, 5)), "image/webp")).json()["rejected"][0]["reason"]


def test_duplicates(send, as_role, media_root):
    as_role("editor")
    data = webp()
    first = upload_one(send, data, "a.webp", "image/webp")
    rejected = send(("again.webp", data, "image/webp")).json()["rejected"][0]
    assert rejected["existing_id"] == first["id"]
    assert len(stored(media_root)) == 4


def test_private_webp_is_not_served(client, send, as_role, db):
    as_role("publisher")
    item = upload_one(send, webp(), "a.webp", "image/webp")
    base = public_base(db, item)
    client.post("/api/v1/auth/logout")
    for variant in ("web", "thumb", "share", "original"):
        assert client.get(f"{base}/{variant}").status_code == 404
    assert client.get(item["preview_url"]).status_code == 401


def test_public_webp_original_stays_private(client, send, as_role, db):
    as_role("publisher")
    item = upload_one(send, webp(), "a.webp", "image/webp", is_public="true")
    client.post("/api/v1/auth/logout")
    base = public_base(db, item)
    assert [client.get(f"{base}/{v}").status_code for v in ("web", "thumb", "share", "original")] == [200, 200, 200, 404]


def test_share_copy_of_png_jpeg_and_pdf(client, send, as_role, db, media_root):
    """PNG and JPEG need no extra file: their web copy is shared. PDFs have none."""
    as_role("publisher")
    for data, name, mime in ((png(), "a.png", "image/png"), (jpeg(), "a.jpg", "image/jpeg")):
        item = upload_one(send, data, name, mime, is_public="true")
        share = client.get(item["public_url"].replace("/web", "/share"))
        assert share.headers["content-type"] == mime and share.content == client.get(item["public_url"]).content
    assert len(stored(media_root)) == 6
    document = upload_one(send, pdf(), "a.pdf", "application/pdf", is_public="true")
    assert client.get(document["public_url"].replace("/web", "/share")).status_code == 404


def test_delete_removes_every_copy(client, send, as_role, media_root):
    as_role("publisher")
    item = upload_one(send, webp(), "a.webp", "image/webp")
    assert len(stored(media_root)) == 4
    assert client.delete(f"{MEDIA}/{item['id']}").status_code == 204
    assert stored(media_root) == []

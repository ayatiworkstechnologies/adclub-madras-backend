"""Checks uploaded bytes and prepares the copies that are stored. Nothing here
trusts the file name or the type the browser sent: both must match the content."""

import re
import threading
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePosixPath

from PIL import Image, ImageCms, ImageOps
from pypdf import PdfReader
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

from app.core.config import settings
from app.modules.media.model import MediaKind


WEB_MAX_SIDE = 2560
THUMB_MAX_SIDE = 480
JPEG_QUALITY = 85
WEBP_QUALITY = 90

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"
PDF_SIGNATURE = b"%PDF-"

# extension -> (kind, MIME type)
ACCEPTED = {
    "png": (MediaKind.IMAGE, "image/png"),
    "jpg": (MediaKind.IMAGE, "image/jpeg"),
    "jpeg": (MediaKind.IMAGE, "image/jpeg"),
    "webp": (MediaKind.IMAGE, "image/webp"),
    "pdf": (MediaKind.DOCUMENT, "application/pdf"),
}

FORMAT_NAMES = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WebP", "application/pdf": "PDF"}
# The names Pillow knows the image formats by
PILLOW_FORMATS = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}

# Decoding is memory-hungry, so only a few images are processed at once.
_image_slots = threading.BoundedSemaphore(2)

_MAX_PDF_OBJECTS = 200_000
_ACTIVE_PDF_KEYS = {"/JS", "/JavaScript", "/EmbeddedFiles", "/EF", "/RichMedia", "/XFA"}
_ACTIVE_PDF_ACTIONS = {"/JavaScript", "/Launch", "/ImportData", "/SubmitForm", "/RichMedia"}


class RejectedFile(Exception):
    """The message is shown to the person uploading."""


@dataclass(frozen=True)
class ImageCopies:

    width: int
    height: int
    web: bytes
    web_width: int
    web_height: int
    thumb: bytes
    # WebP only: a JPEG for link previews, which not every site that reads them can show WebP
    share: bytes | None = None


@dataclass(frozen=True)
class CheckedFile:

    kind: MediaKind
    mime_type: str
    image: ImageCopies | None


def max_bytes(kind: MediaKind) -> int:
    megabytes = settings.MEDIA_MAX_IMAGE_MB if kind == MediaKind.IMAGE else settings.MEDIA_MAX_DOCUMENT_MB
    return megabytes * 1024 * 1024


def clean_name(filename: str | None) -> str:
    """The last path segment without control or formatting characters. Display only."""
    name = re.split(r"[\\/]", filename or "")[-1]
    name = "".join(c for c in name if c.isprintable()).strip()
    if len(name) > 255:
        suffix = PurePosixPath(name).suffix[:10]
        name = name[: 255 - len(suffix)] + suffix
    return name or "untitled"


def check_file(name: str, declared_type: str | None, data: bytes) -> CheckedFile:
    """Raises RejectedFile unless name, declared type and content all agree and are safe."""

    extension = PurePosixPath(name).suffix.lower().lstrip(".")
    if extension not in ACCEPTED:
        raise RejectedFile("Only PNG, JPEG and WebP images and PDF documents are accepted.")
    kind, mime_type = ACCEPTED[extension]

    if not data:
        raise RejectedFile("The file is empty.")
    if len(data) > max_bytes(kind):
        raise RejectedFile(f"The file is larger than {max_bytes(kind) // 1024 // 1024} MB.")
    if (declared_type or "").split(";")[0].strip().lower() != mime_type or not _has_signature(data, mime_type):
        raise RejectedFile(f"The file's content is not a valid {FORMAT_NAMES[mime_type]}.")

    if kind == MediaKind.IMAGE:
        with _image_slots:
            return CheckedFile(kind, mime_type, _prepare_image(data, mime_type))
    _check_pdf(data)
    return CheckedFile(kind, mime_type, None)


def _has_signature(data: bytes, mime_type: str) -> bool:
    if mime_type == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    signature = {"image/png": PNG_SIGNATURE, "image/jpeg": JPEG_SIGNATURE, "application/pdf": PDF_SIGNATURE}[mime_type]
    return data.startswith(signature)


def _webp_is_lossless(data: bytes) -> bool:
    """True when the image data chunk is VP8L, WebP's lossless coding (artwork, as a rule)."""
    position = 12
    while position + 8 <= len(data):
        chunk, size = data[position:position + 4], int.from_bytes(data[position + 4:position + 8], "little")
        if chunk in (b"VP8 ", b"VP8L"):
            return chunk == b"VP8L"
        position += 8 + size + (size & 1)
    return False


def _encode(image: Image.Image, file_format: str, icc_profile: bytes | None, lossless: bool = False) -> bytes:
    """Pixels and colour profile only: no EXIF, location, text or trailing data.
    PNG stays lossless; JPEG is saved at high quality; WebP keeps the source's coding."""
    image.info = {k: v for k, v in image.info.items() if k == "transparency"}
    options = {
        "JPEG": {"quality": JPEG_QUALITY, "progressive": True},
        "WEBP": {"lossless": True} if lossless else {"quality": WEBP_QUALITY, "method": 4},
    }.get(file_format, {})
    out = BytesIO()
    image.save(out, file_format, optimize=True, icc_profile=icc_profile, **options)
    return out.getvalue()


def _cmyk_to_rgb(image: Image.Image, icc_profile: bytes | None) -> Image.Image:
    """Print photographs. Browsers show CMYK unreliably."""
    if icc_profile:
        try:
            source = ImageCms.ImageCmsProfile(BytesIO(icc_profile))
            return ImageCms.profileToProfile(image, source, ImageCms.createProfile("sRGB"), outputMode="RGB")
        except ImageCms.PyCMSError:
            pass  # an unusable profile: fall back to the plain conversion
    return image.convert("RGB")


def _resized(image: Image.Image, side: int) -> Image.Image:
    if max(image.size) <= side:
        return image.copy()
    # Palette images cannot be resampled directly.
    if image.mode == "P" or "transparency" in image.info:
        image = image.convert("RGBA")
    elif image.mode == "1":
        image = image.convert("L")
    copy = image.copy()
    copy.thumbnail((side, side), Image.Resampling.LANCZOS)
    return copy


def _share_copy(web: Image.Image, icc_profile: bytes | None) -> bytes:
    """A JPEG of the web copy, the same size, for link previews. Transparent areas become white,
    as most previews show them."""
    copy = web
    if copy.mode in ("RGBA", "LA", "PA") or (copy.mode == "P" and "transparency" in copy.info):
        rgba = copy.convert("RGBA")
        copy = Image.new("RGB", rgba.size, "white")
        copy.paste(rgba, mask=rgba.getchannel("A"))
    elif copy.mode != "RGB":
        copy = copy.convert("RGB")
    return _encode(copy, "JPEG", icc_profile)


def _prepare_image(data: bytes, mime_type: str) -> ImageCopies:
    file_format = PILLOW_FORMATS[mime_type]
    limit_side = settings.MEDIA_MAX_IMAGE_SIDE
    limit_pixels = settings.MEDIA_MAX_IMAGE_MEGAPIXELS * 1_000_000
    too_big = (
        f"The image is too large. The limit is {limit_side:,} pixels on a side "
        f"and {settings.MEDIA_MAX_IMAGE_MEGAPIXELS} megapixels in total."
    )
    try:
        # Opening reads the header only, so the size is checked before any pixels are decoded.
        with Image.open(BytesIO(data), formats=[file_format]) as source:
            if max(source.size) > limit_side or source.width * source.height > limit_pixels:
                raise RejectedFile(too_big)
            if getattr(source, "is_animated", False):
                raise RejectedFile(f"Animated {FORMAT_NAMES[mime_type]} files are not supported.")
            source.load()
            icc_profile = source.info.get("icc_profile")
            image = ImageOps.exif_transpose(source)

            if image.mode.startswith("I"):  # 16-bit greyscale
                image = image.convert("I").point(lambda value: value / 256).convert("L")
                image.info.pop("transparency", None)
                icc_profile = None

            if image.mode == "CMYK":
                image = _cmyk_to_rgb(image, icc_profile)
                icc_profile = None

            lossless = file_format == "WEBP" and _webp_is_lossless(data)
            web = _resized(image, WEB_MAX_SIDE)
            thumb = _resized(image, THUMB_MAX_SIDE)
            share = _share_copy(web, icc_profile) if file_format == "WEBP" else None
            return ImageCopies(
                width=image.width,
                height=image.height,
                web=_encode(web, file_format, icc_profile, lossless),
                web_width=web.width,
                web_height=web.height,
                thumb=_encode(thumb, file_format, icc_profile, lossless),
                share=share,
            )
    except RejectedFile:
        raise
    except Image.DecompressionBombError:
        raise RejectedFile(too_big) from None
    except Exception:  # Pillow raises many types for damaged files
        raise RejectedFile("The image is damaged and could not be read.") from None


def _check_pdf(data: bytes) -> None:
    """Refuses damaged and encrypted files, and any with scripts, launch actions or attachments."""
    try:
        reader = PdfReader(BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise RejectedFile("Password-protected PDFs are not accepted.")
        if len(reader.pages) == 0:
            raise RejectedFile("The PDF has no pages.")

        seen: set[tuple[int, int]] = set()
        pending: list[object] = [reader.trailer]
        visited = 0
        while pending:
            item = pending.pop()
            if isinstance(item, IndirectObject):
                reference = (item.idnum, item.generation)
                if reference in seen:
                    continue
                seen.add(reference)
                item = item.get_object()
            visited += 1
            if visited > _MAX_PDF_OBJECTS * 10 or len(seen) > _MAX_PDF_OBJECTS:
                raise RejectedFile("The PDF is too complex to check.")
            if isinstance(item, DictionaryObject):
                action = dict.get(item, "/S")
                if isinstance(action, IndirectObject):
                    action = action.get_object()
                if _ACTIVE_PDF_KEYS & item.keys() or (isinstance(action, str) and action in _ACTIVE_PDF_ACTIONS):
                    raise RejectedFile("PDFs with scripts, interactive actions or attachments are not accepted.")
                pending.extend(dict.values(item))
            elif isinstance(item, ArrayObject):
                pending.extend(list.__iter__(item))
    except RejectedFile:
        raise
    except Exception:  # pypdf raises many types for damaged files
        raise RejectedFile("The PDF is damaged and could not be read.") from None

"""Field types for CMS sections. One marker per field gives both its validation and
its form control:

    class HeroSection(SectionContent):
        heading: Annotated[str, Text("Heading", max=80, required=True)] = ""
        image: Annotated[MediaId | None, Media("Background image")] = None

Every field needs a default, because a new section starts empty. `required` is
enforced when publishing, so unfinished drafts can be saved.
"""

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, Any, ClassVar, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo
from pydantic.fields import FieldInfo
from pydantic_core import PydanticCustomError, core_schema

from app.modules.media.model import MediaKind


PUBLISHING = {"publishing": True}

# An asset's id in the media library
MediaId = Annotated[int, Field(gt=0, lt=2**63)]


def problem(message: str) -> PydanticCustomError:
    """A validation error whose text is shown to the editor as written."""
    return PydanticCustomError("content", "{message}", {"message": message})


@dataclass(frozen=True)
class FieldSpec:

    label: str
    hint: str = field(default="", kw_only=True)
    required: bool = field(default=False, kw_only=True)

    type: ClassVar[str]
    missing: ClassVar[str] = "Fill this in before publishing"

    def clean(self, value: Any) -> Any:
        """Returns the tidied value, or raises `problem(...)`. Runs for drafts too."""
        return value

    def is_missing(self, value: Any) -> bool:
        return value in ("", None)

    def describe(self) -> dict[str, Any]:
        """Extra details for the form control."""
        return {}

    def __get_pydantic_core_schema__(self, source: Any, handler: Any) -> core_schema.CoreSchema:
        def check(value: Any, info: ValidationInfo) -> Any:
            value = self.clean(value)
            if self.required and self.is_missing(value) and (info.context or {}).get("publishing"):
                raise problem(self.missing)
            return value

        return core_schema.with_info_after_validator_function(check, handler(source))


def _tidy(value: str, multiline: bool) -> str:
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = "".join(c for c in value if c == "\n" or unicodedata.category(c) not in ("Cc", "Cs"))
    return (value if multiline else value.replace("\n", " ")).strip()


@dataclass(frozen=True)
class Text(FieldSpec):
    """Plain text. Never HTML: the site escapes it."""

    max: int = field(default=200, kw_only=True)
    multiline: bool = field(default=False, kw_only=True)
    # The whole text must match, unless it is empty. `problem` says so to the editor.
    pattern: re.Pattern[str] | None = field(default=None, kw_only=True)
    problem: str = field(default="This does not look right", kw_only=True)
    # The browser control to show: "date" (YYYY-MM-DD) or "time" (HH:MM, 24-hour)
    input: str | None = field(default=None, kw_only=True)
    type = "text"

    def clean(self, value: str) -> str:
        value = _tidy(value, self.multiline)
        if len(value) > self.max:
            raise problem(f"Use at most {self.max} characters")
        if value and self.pattern and not self.pattern.fullmatch(value):
            raise problem(self.problem)
        return value

    def describe(self) -> dict[str, Any]:
        return {"max": self.max, "multiline": self.multiline, **({"input": self.input} if self.input else {})}


_STARRED = re.compile(r"(?<!\S)\*([^\s*](?:[^*\n]*[^\s*])?)\*(?!\S)")


@dataclass(frozen=True)
class Heading(FieldSpec):
    """A designed headline: one line of text per line on the page, with the highlighted
    words between stars."""

    lines: int = field(kw_only=True)
    line_max: int = field(kw_only=True)
    # On phones the highlighted words get a line of their own. These are the longest runs
    # that still fit a 320px screen.
    plain_max: int = field(default=16, kw_only=True)
    highlight_max: int = field(default=12, kw_only=True)
    type = "text"

    def clean(self, value: str) -> str:
        lines = [" ".join(line.split()) for line in _tidy(value, multiline=True).split("\n") if line.strip()]
        if len(lines) > self.lines:
            raise problem(f"Use at most {self.lines} {'line' if self.lines == 1 else 'lines'}")
        if any(len(line.replace("*", "")) > self.line_max for line in lines):
            raise problem(f"Use at most {self.line_max} characters on each line")
        value = "\n".join(lines)
        if value and (value.count("*") != 2 or not _STARRED.search(value)):
            raise problem("Put stars around the words to highlight, with their punctuation: The *Heartbeat.*")
        for line in lines:
            before, *marked = line.split("*")
            if marked and len(marked[0]) > self.highlight_max:
                raise problem(f"Highlight at most {self.highlight_max} characters")
            if any(len(run.strip()) > self.plain_max for run in (before, *marked[1:])):
                raise problem(f"Use at most {self.plain_max} characters in a row without highlighting")
        return value

    def describe(self) -> dict[str, Any]:
        size = f"{self.lines} {'line' if self.lines == 1 else 'lines'} of {self.line_max} characters"
        highlight = min(self.highlight_max, self.line_max)
        hint = f"Up to {size}. Put *stars* around the words to highlight, up to {highlight} characters. Shown in capitals."
        hint = f"{self.hint} {hint}" if self.hint else hint
        # Room for the line breaks and both stars
        return {"max": self.lines * (self.line_max + 1) + 2, "multiline": True, "hint": hint}


_LINK = re.compile(r"(https?://[^\s/?#]+\S*|mailto:[^\s@]+@[^\s@]+|tel:\+?[\d\-() ]+|/(?![/\\])\S*|#\S+)", re.IGNORECASE)


@dataclass(frozen=True)
class Link(FieldSpec):
    """A web address, a page on this site, an email address or a phone number."""

    type = "link"

    def clean(self, value: str) -> str:
        value = _tidy(value, multiline=False)
        if value and (len(value) > 500 or "\\" in value or not _LINK.fullmatch(value)):
            raise problem("Enter a full address (https://…) or a page on this site (/about)")
        return value


@dataclass(frozen=True)
class Choice(FieldSpec):
    """One of a fixed set, as (value, label) pairs. Give the field one of them as default."""

    options: tuple[tuple[str, str], ...] = field(kw_only=True)
    type = "choice"

    def clean(self, value: str) -> str:
        if value not in dict(self.options):
            raise problem("Choose one of the options")
        return value

    def describe(self) -> dict[str, Any]:
        return {"options": [{"value": value, "label": label} for value, label in self.options]}


@dataclass(frozen=True)
class Toggle(FieldSpec):

    type = "toggle"


@dataclass(frozen=True)
class Media(FieldSpec):
    """One file from the media library, stored by id. Its alt text stays with the file."""

    kind: MediaKind = field(default=MediaKind.IMAGE, kw_only=True)
    type = "media"
    missing = "Choose a file before publishing"

    def describe(self) -> dict[str, Any]:
        return {"kind": self.kind}


@dataclass(frozen=True)
class MediaList(Media):
    """Several files from the media library, in order, stored as a list of ids: an album's
    photographs. Each one is protected, checked and published like a single `Media`.
    `cover_field` names a `Media` field beside it that the editor can fill from the list."""

    max: int = field(default=500, kw_only=True)
    cover_field: str | None = field(default=None, kw_only=True)
    type = "media_list"
    missing = "Add at least one before publishing"

    def is_missing(self, value: list) -> bool:
        return not value

    def clean(self, value: list) -> list:
        if len(value) > self.max:
            raise problem(f"Use at most {self.max}")
        if len(set(value)) != len(value):
            raise problem("A file is in the list twice")
        return value

    def describe(self) -> dict[str, Any]:
        return {"kind": self.kind, "max": self.max, **({"cover_field": self.cover_field} if self.cover_field else {})}


_RECORD_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


@dataclass(frozen=True)
class RecordLink(FieldSpec):
    """A record of another collection, stored by its id: an album's event. The website
    shows the link only while that record is published."""

    page: str = field(kw_only=True)
    collection: str = field(kw_only=True)
    type = "record"

    def clean(self, value: str) -> str:
        value = value.strip()
        if value and not _RECORD_ID.fullmatch(value):
            raise problem("Choose one from the list")
        return value

    def describe(self) -> dict[str, Any]:
        return {"page": self.page, "collection": self.collection}


@dataclass(frozen=True)
class Items(FieldSpec):
    """An ordered list of small groups of fields: `list[SomeItem]`."""

    item: str = field(default="item", kw_only=True)
    # Needed to publish
    min: int = field(default=1, kw_only=True)
    max: int = field(default=12, kw_only=True)
    type = "items"

    @property
    def missing(self) -> str:
        return f"Add at least {'one' if self.min == 1 else self.min} before publishing"

    def is_missing(self, value: list) -> bool:
        return len(value) < self.min

    def clean(self, value: list) -> list:
        if len(value) > self.max:
            raise problem(f"Use at most {self.max}")
        return value

    def describe(self) -> dict[str, Any]:
        return {"item": self.item, "max": self.max}


Path = tuple[str | int, ...]


class SectionContent(BaseModel):
    """Base for a section's content, and for the items in its lists."""

    model_config = ConfigDict(extra="forbid")

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        """Rules that involve more than one field, as (path, message). Not called for items."""
        return []


# --- Reading a content model -----------------------------------------------

def spec_of(name: str, info: FieldInfo) -> FieldSpec:
    spec = next((m for m in info.metadata if isinstance(m, FieldSpec)), None)
    if spec is None or info.is_required():
        raise TypeError(f"CMS field '{name}' needs a field type and a default")
    return spec


def item_model(info: FieldInfo) -> type[SectionContent]:
    return get_args(info.annotation)[0]


def describe_fields(model: type[SectionContent]) -> list[dict[str, Any]]:
    """What the admin editor needs to draw the form."""
    result = []
    for name, info in model.model_fields.items():
        spec = spec_of(name, info)
        entry = {
            "name": name, "type": spec.type, "label": spec.label, "hint": spec.hint, "required": spec.required,
            **spec.describe(),
        }
        if isinstance(spec, Items):
            entry["fields"] = describe_fields(item_model(info))
            entry["blank"] = item_model(info)().model_dump(mode="json")
        result.append(entry)
    return result


def map_media(
    model: type[SectionContent], data: dict[str, Any], change: Callable[[Path, int, Media], Any], path: Path = ()
) -> dict[str, Any]:
    """A copy of validated content with every chosen media id replaced by `change(...)`."""
    result = dict(data)
    for name, info in model.model_fields.items():
        spec, value = spec_of(name, info), data[name]
        if isinstance(spec, MediaList):
            # A file that is gone or private is left out, as a single field would be empty.
            changed = (change((*path, name, i), media_id, spec) for i, media_id in enumerate(value))
            result[name] = [item for item in changed if item is not None]
        elif isinstance(spec, Media) and value is not None:
            result[name] = change((*path, name), value, spec)
        elif isinstance(spec, Items):
            inner = item_model(info)
            result[name] = [map_media(inner, row, change, (*path, name, i)) for i, row in enumerate(value)]
    return result

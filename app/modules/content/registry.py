"""The pages and sections editors can change. They are fixed in code: adding one means
adding a content model here and a matching component on the site."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Annotated, Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.modules.content.fields import (
    PUBLISHING,
    Items,
    Media,
    MediaId,
    MediaList,
    Path,
    SectionContent,
    Text,
    Toggle,
    describe_fields,
    item_model,
    spec_of,
)
from app.modules.roles.permissions import PermissionCode


logger = logging.getLogger(__name__)


class ContentInvalid(Exception):
    """`errors` pairs each field's path with a message for the editor."""

    def __init__(self, errors: list[tuple[Path, str]]) -> None:
        self.errors = errors


@dataclass(frozen=True)
class Section:

    key: str
    label: str
    description: str
    model: type[SectionContent]
    # Set when this is a record: then `key` is "<collection>~<id>"
    collection: "Collection | None" = None

    @property
    def fields(self) -> list[dict[str, Any]]:
        return describe_fields(self.model)

    def blank(self) -> dict[str, Any]:
        return self.model().model_dump(mode="json")

    def validate(self, data: dict[str, Any], *, publishing: bool = False) -> dict[str, Any]:
        """Returns tidied content, or raises ContentInvalid."""
        try:
            content = self.model.model_validate(data, context=PUBLISHING if publishing else None)
        except ValidationError as error:
            raise ContentInvalid(
                [
                    (e["loc"], e["msg"] if e["type"] == "content" else "This value is not accepted")
                    for e in error.errors(include_url=False, include_input=False)
                ]
            ) from None
        if found := content.check(publishing):
            raise ContentInvalid(found)
        return content.model_dump(mode="json")

    def recover(self, data: dict[str, Any]) -> tuple[dict[str, Any], list[tuple[Path, str]]]:
        """Stored content for editing, with what no longer fits the fields. Nothing is
        dropped: a value that breaks a rule made since it was saved, such as a shorter limit,
        is kept as it was and reported, so that the editor fixes it rather than loses it.
        Only values of another kind (a field that changed type) fall back to empty."""
        try:
            return self.validate(data), []
        except ContentInvalid as error:
            problems = error.errors
        kept = _keep(self.model, data)
        try:
            self.validate(kept)
        except ContentInvalid as error:
            problems = error.errors
        return kept, problems

    def load(self, data: dict[str, Any]) -> dict[str, Any]:
        """Reads stored content for display only (lists, previews). If the fields have
        changed since it was saved, the parts that still fit are kept. Never save the result:
        use `recover` for anything an editor can save."""
        try:
            return self.validate(data)
        except ContentInvalid:
            logger.warning("Stored content no longer fits section '%s'; keeping the parts that do", self.key)
        content = self.blank()
        for name in content.keys() & data.keys():
            try:
                content = self.validate({**content, name: data[name]})
            except ContentInvalid:
                continue
        return content


def _keep(model: type[SectionContent], data: dict[str, Any]) -> dict[str, Any]:
    """`data` on the model's blank: every stored value of the right kind is kept as it is."""
    result = model().model_dump(mode="json")
    for name, info in model.model_fields.items():
        if name not in data:
            continue
        spec, value = spec_of(name, info), data[name]
        if isinstance(spec, Items):
            if isinstance(value, list):
                result[name] = [_keep(item_model(info), row) for row in value if isinstance(row, dict)]
        elif isinstance(spec, MediaList):
            if isinstance(value, list):
                result[name] = [i for i in value if isinstance(i, int) and not isinstance(i, bool)]
        elif isinstance(spec, Media):
            if value is None or (isinstance(value, int) and not isinstance(value, bool)):
                result[name] = value
        elif isinstance(spec, Toggle):
            if isinstance(value, bool):
                result[name] = value
        elif isinstance(value, str):
            result[name] = value
    return result


RECORD_SEPARATOR = "~"


@dataclass(frozen=True)
class Collection:
    """An ordered list of records, each with its own draft, history and published version.
    The website shows it inside one of the page's sections."""

    key: str
    label: str
    description: str
    # One record, in lower case: "president"
    item: str
    model: type[SectionContent]
    # Key of the section that shows it. Without that section on the website, no record is public.
    section: str
    # The text field that names a record
    title_field: str
    # A short line about a record, from its data
    summary: Callable[[dict[str, Any]], str]
    photo_field: str | None = None
    # No two published records may have the same title, or the same `unique_field`
    unique: bool = False
    unique_field: str | None = None
    # Where a new record goes
    new_first: bool = False
    max: int = 200
    # Records kept in the order of their content, such as their date, instead of an order
    # chosen by hand. Gives the sort key of a record's data; `newest_first` reverses it.
    sort: Callable[[dict[str, Any]], Any] | None = None
    newest_first: bool = False
    # Short values the admin list filters on, from a record's data and the time now
    facts: Callable[[dict[str, Any], datetime], dict[str, str]] | None = None
    # Fills in a new record's other fields from the ones it was added with
    prepare: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    # (fact, label, ((value, label), ...)) for each filter of the admin list
    filters: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = ()
    # Whether the website may show a published record, from its data. Without it, every one.
    is_public: Callable[[dict[str, Any]], bool] | None = None
    # A rule that depends on something outside the record, such as a site setting. Read once
    # for each public page; gives the test for a record's data, or None when all may be shown.
    # It never applies in the admin or the preview.
    public_rule: Callable[[Session], Callable[[dict[str, Any]], bool] | None] | None = None

    def shows(self, data: dict[str, Any]) -> bool:
        return self.is_public is None or self.is_public(data)

    @property
    def orderable(self) -> bool:
        return self.sort is None

    def sorted(self, items: list[Any], data: Callable[[Any], dict[str, Any]]) -> list[Any]:
        """`items` in the collection's order, when it has its own. The sort is stable."""
        if self.sort is None:
            return items
        return sorted(items, key=lambda item: self.sort(data(item)), reverse=self.newest_first)

    def record_key(self, record_id: str) -> str:
        return f"{self.key}{RECORD_SEPARATOR}{record_id}"

    def record(self, key: str) -> Section:
        return Section(key, self.item.capitalize(), self.description, self.model, self)


@dataclass(frozen=True)
class Page:

    slug: str
    title: str
    description: str
    sections: tuple[Section, ...]
    # Address on the site, if it has one
    path: str | None = None
    collections: tuple[Collection, ...] = ()
    # Needed to change or publish the page, besides the content permissions
    permission: PermissionCode | None = None

    def collection(self, key: str) -> Collection | None:
        return next((c for c in self.collections if c.key == key), None)

    def section(self, key: str) -> Section | None:
        """A section, or a record of a collection. Says nothing about whether the record exists."""
        name, separator, record_id = key.partition(RECORD_SEPARATOR)
        if separator:
            collection = self.collection(name)
            return collection.record(key) if collection and record_id else None
        return next((s for s in self.sections if s.key == key), None)


class SeoContent(SectionContent):

    title: Annotated[str, Text("Search title", max=70, hint="Shown in search results and the browser tab. Empty uses the page's own title.")] = ""
    description: Annotated[str, Text("Search description", max=200, multiline=True, hint="One or two sentences under the title in search results.")] = ""
    share_image: Annotated[MediaId | None, Media("Sharing image", hint="Shown when the page is shared. 1200 × 630 works best.")] = None
    hide_from_search: Annotated[bool, Toggle("Hide this page from search engines")] = False


SEO_KEY = "seo"
_SEO = Section(SEO_KEY, "Search and sharing", "How the page appears in search results and shared links", SeoContent)

PAGES: dict[str, Page] = {}


def register_page(page: Page) -> None:
    """Every page also gets the search and sharing section."""
    sections = (*page.sections, _SEO)
    # Sections and collections share the addresses of the admin pages.
    keys = [part.key for part in (*sections, *page.collections)]
    if page.slug in PAGES or len(set(keys)) != len(keys):
        raise ValueError(f"CMS page '{page.slug}' or one of its section keys is registered twice")
    for part in (*sections, *page.collections):
        describe_fields(part.model)  # fails at startup if a field is set up wrongly
    for collection in page.collections:
        fields = collection.model.model_fields
        if collection.section not in keys or {collection.title_field, collection.unique_field or collection.title_field} - fields.keys():
            raise ValueError(f"Collection '{collection.key}' names a section or field that does not exist")
    PAGES[page.slug] = replace(page, sections=sections)

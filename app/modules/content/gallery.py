"""The gallery (`/gallery`): its heading, and the albums, each saved, previewed and
published on its own with its photographs in order.

Albums keep the order of their date, newest first. Photographs stay in the media library,
which keeps every original and serves web-sized copies and thumbnails. The homepage shows
the covers of the albums chosen for it. Changing a field needs the matching change in the
website's `src/lib/cms/gallery.ts`.
"""

from datetime import date
from typing import Annotated, Any

from pydantic import Field

from app.modules.content.events import DATE, SLUG, slugify
from app.modules.content.fields import Heading, Media, MediaId, MediaList, Path, RecordLink, SectionContent, Text, Toggle
from app.modules.content.registry import Collection, Page, Section, register_page


# The homepage collage has eleven places.
HOMEPAGE_PLACES = 11


class Grid(SectionContent):

    heading: Annotated[
        str, Heading("Heading", lines=2, line_max=22, plain_max=16, highlight_max=12, required=True)
    ] = ""
    text: Annotated[str, Text("Text", max=300, multiline=True, required=True)] = ""
    empty_message: Annotated[str, Text("When there are no albums", max=160, required=True)] = ""


class Album(SectionContent):

    title: Annotated[str, Text("Title", max=160, required=True)] = ""
    slug: Annotated[
        str,
        Text(
            "Web address", max=120, required=True, pattern=SLUG,
            problem="Use lower-case letters, numbers and single hyphens, such as adtalks-8-photos",
            hint="The end of the album's address: /gallery/… Changing it after publishing breaks shared links.",
        ),
    ] = ""
    date: Annotated[str, Text("Date", max=10, input="date", required=True, pattern=DATE, problem="Enter a date")] = ""
    event: Annotated[str, RecordLink("Event", page="events", collection="events", hint="Optional. The album page links to it while it is published.")] = ""
    hosted_by: Annotated[str, Text("Hosted by", max=80)] = ""
    venue: Annotated[str, Text("Venue", max=200, hint="Shown under “Hosted by”.")] = ""
    company: Annotated[str, Text("Company", max=80, hint="Optional, when it is not the host.")] = ""
    description_title: Annotated[str, Text("Heading above the description", max=160)] = ""
    description: Annotated[str, Text("Description", max=20000, multiline=True, hint="Leave an empty line between paragraphs.")] = ""
    cover: Annotated[
        MediaId | None, Media("Cover photo", hint="Shown in the gallery and on the homepage. Without one the card says so.")
    ] = None
    photos: Annotated[
        list[MediaId],
        MediaList(
            "Photographs", max=500, cover_field="cover",
            hint="In the order of the album. Add several at once, or upload new ones from the picker.",
        ),
    ] = Field(default_factory=list)
    on_homepage: Annotated[bool, Toggle("Show on the homepage", hint=f"The homepage shows {HOMEPAGE_PLACES} album covers: the chosen albums first, newest first, then the newest others.")] = False
    seo_title: Annotated[str, Text("Search title", max=70, hint="Optional. The title is used without it.")] = ""
    seo_description: Annotated[str, Text("Search description", max=160, hint="Optional. Date, host and venue are used without it.")] = ""

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        errors: list[tuple[Path, str]] = []
        if self.date:
            try:
                date.fromisoformat(self.date)
            except ValueError:
                errors.append((("date",), "This date does not exist"))
        if publishing and self.on_homepage and self.cover is None:
            errors.append((("cover",), "Choose a cover photo, or take the album off the homepage"))
        return errors


def _summary(data: dict[str, Any]) -> str:
    try:
        day = date.fromisoformat(data["date"]).strftime("%d %b %Y")
    except ValueError:
        day = ""
    count = len(data["photos"])
    photos = "no photos" if count == 0 else "1 photo" if count == 1 else f"{count} photos"
    return " · ".join(filter(None, (day, photos, data["venue"])))


def _facts(data: dict[str, Any], _now: Any) -> dict[str, str]:
    return {
        "photos": "some" if data["photos"] else "none",
        "homepage": "yes" if data["on_homepage"] else "no",
        "year": data["date"][:4],
    }


def _new(data: dict[str, Any]) -> dict[str, Any]:
    return {**data, "slug": data["slug"] or slugify(data["title"])}


register_page(
    Page(
        slug="gallery",
        title="Gallery",
        description="The gallery: its heading and every album.",
        path="/gallery",
        sections=(Section("grid", "Albums", "Heading and text above the albums", Grid),),
        collections=(
            Collection(
                key="albums", label="Albums", item="album", section="grid",
                description="Every album, newest first. Each one has its own page on the website.",
                model=Album, title_field="title", photo_field="cover", unique=True, unique_field="slug",
                max=2000, summary=_summary,
                sort=lambda data: data["date"], newest_first=True,
                facts=_facts, prepare=_new,
                filters=(
                    ("photos", "Photos", (("some", "With photos"), ("none", "Without photos"))),
                    ("homepage", "Homepage", (("yes", "On the homepage"), ("no", "Not on the homepage"))),
                ),
            ),
        ),
    )
)

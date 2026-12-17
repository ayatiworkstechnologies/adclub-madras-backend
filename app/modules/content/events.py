"""The events calendar (`/events`): its introduction, the three programme pillars, and the
events themselves, each saved, previewed and published on its own.

Events keep the order of their date, newest first. Whether an event is upcoming, on now or
over is worked out in the club's time zone. Artwork, the torn strips and the animations
stay in the website's code. Changing a field needs the matching change in the website's
`src/lib/cms/events.ts`.
"""

import re
import unicodedata
from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated, Any, Literal

from pydantic import Field

from app.modules.content.fields import Choice, Heading, Items, Link, Media, MediaId, Path, SectionContent, Text
from app.modules.content.registry import Collection, Page, Section, register_page


# Chennai. India keeps one offset all year, so no time zone database is needed.
CLUB_TIME = timezone(timedelta(hours=5, minutes=30), "IST")

DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
AMOUNT = re.compile(r"\d{1,6}")

PILLARS = (("inspire", "Inspire"), ("educate", "Educate"), ("engage", "Engage"))
FEES = (("free", "Free"), ("paid", "Paid"), ("general", "General"))


def _day(value: str) -> date | None:
    try:
        return date.fromisoformat(value) if DATE.fullmatch(value) else None
    except ValueError:
        return None


def _clock(value: str) -> time | None:
    return time.fromisoformat(value) if TIME.fullmatch(value) else None


# --- Sections --------------------------------------------------------------

class Intro(SectionContent):

    heading: Annotated[
        str, Heading("Heading", lines=2, line_max=22, plain_max=16, highlight_max=12, required=True)
    ] = ""
    text: Annotated[str, Text("Text", max=600, multiline=True, required=True, hint="Leave an empty line between paragraphs.")] = ""


class Programme(SectionContent):

    title: Annotated[str, Text("Name", max=24, required=True)] = ""
    description: Annotated[str, Text("Description", max=320, multiline=True, required=True)] = ""
    link: Annotated[str, Link("Its page", hint="Optional, such as /programmes/adtalks. The name then links there.")] = ""


class Pillar(SectionContent):

    title: Annotated[str, Text("Title", max=28, required=True, hint="Such as 01 - Inspire")] = ""
    subtitle: Annotated[str, Text("Subtitle", max=60, required=True)] = ""
    programmes: Annotated[list[Programme], Items("Programmes", item="programme", max=8, required=True)] = Field(default_factory=list)


class Pillars(SectionContent):

    pillars: Annotated[
        list[Pillar],
        Items("Pillars", item="pillar", min=3, max=3, required=True, hint="Always three, in this order: Inspire, Educate, Engage. Events are filed under them."),
    ] = Field(default_factory=list)


class Listing(SectionContent):

    empty_message: Annotated[str, Text("When no event matches a filter", max=160, required=True)] = ""


# --- Records ---------------------------------------------------------------

class Note(SectionContent):

    text: Annotated[str, Text("Line", max=2000, required=True)] = ""


class Event(SectionContent):

    title: Annotated[str, Text("Title", max=160, required=True)] = ""
    slug: Annotated[
        str,
        Text(
            "Web address", max=120, required=True, pattern=SLUG,
            problem="Use lower-case letters, numbers and single hyphens, such as adtalks-18-the-big-idea",
            hint="The end of the event's address: /events/… Changing it after publishing breaks shared links.",
        ),
    ] = ""
    kind: Annotated[str, Text("Type of event", max=20, required=True, hint="On the paper tag and the homepage ticket, such as #AdTalks or Special Talk.")] = ""
    pillar: Annotated[str, Choice("Pillar", options=PILLARS, required=True)] = "inspire"
    start_date: Annotated[str, Text("Date", max=10, input="date", required=True, pattern=DATE, problem="Enter a date")] = ""
    end_date: Annotated[str, Text("Last day", max=10, input="date", pattern=DATE, problem="Enter a date", hint="Only for events over several days.")] = ""
    start_time: Annotated[str, Text("Starts", max=5, input="time", required=True, pattern=TIME, problem="Enter a time")] = ""
    end_time: Annotated[str, Text("Ends", max=5, input="time", pattern=TIME, problem="Enter a time")] = ""
    reporting_time: Annotated[str, Text("Reporting time", max=5, input="time", pattern=TIME, problem="Enter a time")] = ""
    venue: Annotated[str, Text("Venue", max=160)] = ""
    poster: Annotated[MediaId | None, Media("Poster", hint="Any shape; it is shown whole inside the torn frame. Without one the frame says so.")] = None
    fee_type: Annotated[str, Choice("Entry fee", options=FEES)] = "general"
    member_fee: Annotated[str, Text("Members pay (₹)", max=6, pattern=AMOUNT, problem="Enter whole rupees, such as 350")] = ""
    non_member_fee: Annotated[str, Text("Non-members pay (₹)", max=6, pattern=AMOUNT, problem="Enter whole rupees, such as 550")] = ""
    fee_note: Annotated[str, Text("Fee in words", max=120, hint="Optional. Shown instead of the amounts.")] = ""
    streaming_link: Annotated[str, Link("Recording or live stream")] = ""
    registration_link: Annotated[str, Link("Registration page", hint="While registrations are open. Without it the page says N/A.")] = ""
    notes: Annotated[list[Note], Items("More information", item="line", min=0, max=40)] = Field(default_factory=list)
    seo_title: Annotated[str, Text("Search title", max=70, hint="Optional. The title is used without it.")] = ""
    seo_description: Annotated[str, Text("Search description", max=160, hint="Optional. Type, date and venue are used without it.")] = ""

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        errors: list[tuple[Path, str]] = []
        start, end = _day(self.start_date), _day(self.end_date)
        if self.start_date and not start:
            errors.append((("start_date",), "This date does not exist"))
        if self.end_date and not end:
            errors.append((("end_date",), "This date does not exist"))
        if start and end and end < start:
            errors.append((("end_date",), "The last day is before the first"))
        if self.end_time and self.start_time and (not end or end == start) and self.end_time <= self.start_time:
            errors.append((("end_time",), "The event ends before it starts"))
        if publishing and self.fee_type == "paid" and not self.fee_note:
            errors += [((name,), "Enter the amount, or the fee in words") for name in ("member_fee", "non_member_fee") if not getattr(self, name)]
        return errors


When = Literal["upcoming", "ongoing", "past"]


def timing(data: dict[str, Any], now: datetime) -> When:
    """Whether an event is still to come, on now or over, at the club's local time.
    Without an end time an event lasts until the end of its last day."""
    start_day = _day(data["start_date"])
    if start_day is None:
        return "upcoming"  # an unfinished draft
    start = datetime.combine(start_day, _clock(data["start_time"]) or time(0), CLUB_TIME)
    last_day = _day(data["end_date"]) or start_day
    finish = _clock(data["end_time"])
    end = datetime.combine(last_day, finish, CLUB_TIME) if finish else datetime.combine(last_day + timedelta(days=1), time(0), CLUB_TIME)
    if now < start:
        return "upcoming"
    return "ongoing" if now < end else "past"


def _summary(data: dict[str, Any]) -> str:
    day = _day(data["start_date"])
    return " · ".join(filter(None, (data["kind"], day and day.strftime("%d %b %Y"), data["venue"])))


def slugify(title: str) -> str:
    """“#AdTalks 18 – The Big Idea” → adtalks-18-the-big-idea"""
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return "-".join(re.findall(r"[a-z0-9]+", ascii_title.lower()))[:120].strip("-")


def _new(data: dict[str, Any]) -> dict[str, Any]:
    return {**data, "slug": data["slug"] or slugify(data["title"])}


def _facts(data: dict[str, Any], now: datetime) -> dict[str, str]:
    return {"when": timing(data, now), "pillar": data["pillar"], "date": data["start_date"]}


register_page(
    Page(
        slug="events",
        title="Events",
        description="The Ad ‘Clubbin’ Calendar: introduction, pillars and every event.",
        path="/events",
        sections=(
            Section("intro", "Introduction", "“Your billboard to what’s next” and its text", Intro),
            Section("pillars", "Inspire, Educate, Engage", "The three black panels and their programmes", Pillars),
            Section("list", "All events", "The filters and the list of events", Listing),
        ),
        collections=(
            Collection(
                key="events", label="Events", item="event", section="list",
                description="Every event in the calendar, newest first. Each one has its own page on the website.",
                model=Event, title_field="title", photo_field="poster", unique=True, unique_field="slug",
                max=5000, summary=_summary,
                sort=lambda data: (data["start_date"], data["start_time"]), newest_first=True,
                facts=_facts, prepare=_new,
                filters=(
                    ("when", "When", (("upcoming", "Upcoming"), ("ongoing", "On now"), ("past", "Past"))),
                    ("pillar", "Pillar", PILLARS),
                ),
            ),
        ),
    )
)

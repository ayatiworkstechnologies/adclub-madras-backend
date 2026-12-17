"""The About Us page: six sections, and three collections whose records are saved, ordered
and published one by one. A collection is shown inside the section it belongs to.

Banner artwork, drawn lettering, layout and motion stay in the website's code. Changing a
field here needs the matching change in the website's `src/lib/cms/about.ts`.
"""

import re
from typing import Annotated, Any

from pydantic import Field

from app.modules.content.fields import Heading, Items, Media, MediaId, Path, SectionContent, Text
from app.modules.content.registry import Collection, Page, Section, register_page


PARAGRAPHS = "Leave an empty line between paragraphs."

YEAR = re.compile(r"(18|19|20)\d\d")
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
PHONE = re.compile(r"\+?\d[\d ()-]{5,18}\d")

Email = Annotated[str, Text("Email address", max=120, required=True, pattern=EMAIL, problem="Enter a full email address")]


def OneLineHeading(line_max: int) -> Heading:
    return Heading("Heading", lines=1, line_max=line_max, plain_max=12, highlight_max=10, required=True)


# --- Sections --------------------------------------------------------------

class Benefit(SectionContent):

    highlight: Annotated[str, Text("Yellow words", max=60, required=True)] = ""
    text: Annotated[str, Text("Text", max=200, multiline=True, required=True)] = ""


class Phone(SectionContent):

    number: Annotated[str, Text("Number", max=20, required=True, pattern=PHONE, problem="Enter a phone number")] = ""


class Legacy(SectionContent):

    heading: Annotated[
        str, Heading("Heading", lines=2, line_max=20, plain_max=12, highlight_max=10, required=True)
    ] = ""
    text: Annotated[str, Text("Text", max=2600, multiline=True, required=True, hint=PARAGRAPHS)] = ""
    photo: Annotated[
        MediaId | None, Media("Photograph", required=True, hint="Landscape. Cropped to the organic frame.")
    ] = None
    benefits: Annotated[
        list[Benefit], Items("Handwritten benefits", item="benefit", max=6, required=True)
    ] = Field(default_factory=list)
    contact_text: Annotated[str, Text("Contact line", max=120, required=True)] = ""
    email: Email = ""
    phones: Annotated[list[Phone], Items("Phone buttons", item="phone", max=4, required=True)] = Field(default_factory=list)


class Journey(SectionContent):

    heading: Annotated[
        str, Heading("Heading", lines=2, line_max=16, plain_max=12, highlight_max=10, required=True)
    ] = ""
    intro: Annotated[str, Text("Introduction", max=420, multiline=True, required=True)] = ""


class PastPresidents(SectionContent):

    heading: Annotated[str, OneLineHeading(16)] = ""
    count_label: Annotated[str, Text("Black label", max=28, required=True, hint="For example: 45+ Past Presidents.")] = ""


class ExecutiveCommittee(SectionContent):

    heading: Annotated[str, OneLineHeading(20)] = ""
    subheading: Annotated[str, Text("Line under the heading", max=60, required=True)] = ""


class Feature(SectionContent):

    title: Annotated[str, Text("Title", max=28, required=True)] = ""
    description: Annotated[str, Text("Description", max=110, multiline=True, required=True)] = ""


class Line(SectionContent):

    text: Annotated[str, Text("Text", max=90, required=True)] = ""


class Tariff(SectionContent):

    label: Annotated[str, Text("Day or service", max=40, required=True)] = ""
    member: Annotated[str, Text("Member price", max=18, required=True)] = ""
    non_member: Annotated[str, Text("Non-member price", max=18, required=True)] = ""


class Facilities(SectionContent):

    heading: Annotated[str, OneLineHeading(16)] = ""
    title: Annotated[str, Text("Title", max=80, required=True)] = ""
    intro: Annotated[str, Text("Introduction", max=900, multiline=True, required=True, hint=PARAGRAPHS)] = ""
    why_heading: Annotated[str, Text("Reasons: heading", max=30, required=True)] = ""
    why_tagline: Annotated[str, Text("Reasons: small line", max=50, required=True)] = ""
    features: Annotated[list[Feature], Items("Reasons", item="reason", max=6, required=True)] = Field(default_factory=list)
    amenities_heading: Annotated[str, Text("Uses: heading", max=30, required=True)] = ""
    amenities_intro: Annotated[str, Text("Uses: introduction", max=120, multiline=True, required=True)] = ""
    amenities: Annotated[list[Line], Items("Uses", item="use", max=8, required=True)] = Field(default_factory=list)
    tariff_heading: Annotated[str, Text("Tariff: heading", max=40, required=True)] = ""
    tariff: Annotated[list[Tariff], Items("Tariff", item="row", max=10, required=True)] = Field(default_factory=list)
    terms_heading: Annotated[str, Text("Booking terms: heading", max=30, required=True)] = ""
    terms: Annotated[list[Line], Items("Booking terms", item="term", max=10, required=True)] = Field(default_factory=list)
    contact_eyebrow: Annotated[str, Text("Booking card: small line", max=30, required=True)] = ""
    contact_heading: Annotated[str, Text("Booking card: heading", max=30, required=True)] = ""
    contact_text: Annotated[str, Text("Booking card: text", max=240, multiline=True, required=True)] = ""
    phone: Annotated[
        str,
        Text(
            "Phone number", max=10, required=True, hint="Ten digits, without +91.",
            pattern=re.compile(r"\d{10}"), problem="Enter the ten digits, without spaces or +91",
        ),
    ] = ""
    email: Email = ""


class Moment(SectionContent):

    label: Annotated[str, Text("Button", max=12, required=True, hint="For example: 1970s.")] = ""
    outline: Annotated[str, Text("Large number, outlined half", max=2, required=True, hint="For example: 19.")] = ""
    solid: Annotated[str, Text("Large number, yellow half", max=2, required=True, hint="For example: 70.")] = ""
    caption: Annotated[str, Text("Words after the number", max=28)] = ""
    description: Annotated[str, Text("Story", max=340, multiline=True, required=True)] = ""


class LegendaryJourney(SectionContent):

    heading: Annotated[str, OneLineHeading(18)] = ""
    intro: Annotated[str, Text("Introduction", max=360, multiline=True, required=True)] = ""
    moments: Annotated[list[Moment], Items("Moments", item="moment", max=9, required=True)] = Field(default_factory=list)


# --- Records ---------------------------------------------------------------

class Milestone(SectionContent):

    year: Annotated[str, Text("Year", max=4, required=True, pattern=YEAR, problem="Enter a year, such as 1977")] = ""
    description: Annotated[str, Text("Description", max=260, multiline=True, required=True)] = ""


class President(SectionContent):

    name: Annotated[str, Text("Name", max=40, required=True)] = ""
    organisation: Annotated[str, Text("Organisation", max=40, required=True)] = ""
    photo: Annotated[MediaId | None, Media("Portrait", hint="Landscape, 247 × 163 or larger. Without one, the card shows initials.")] = None
    start: Annotated[str, Text("First year", max=4, required=True, pattern=YEAR, problem="Enter a year, such as 2023")] = ""
    end: Annotated[str, Text("Last year", max=4, required=True, pattern=YEAR, problem="Enter a year, such as 2025")] = ""

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        if self.start and self.end and self.end < self.start:
            return [(("end",), "The last year is before the first year")]
        return []


class Member(SectionContent):

    name: Annotated[str, Text("Name", max=60, required=True)] = ""
    detail: Annotated[str, Text("Position and company", max=120)] = ""


class OfficeBearer(SectionContent):

    role: Annotated[str, Text("Role", max=40, required=True)] = ""
    name: Annotated[str, Text("Name", max=60, required=True)] = ""
    detail: Annotated[str, Text("Position and company", max=120)] = ""


def group(label: str, item: str) -> Any:
    return Items(label, item=item, max=40)


class Committee(SectionContent):

    term: Annotated[
        str,
        Text(
            "Term", max=9, required=True, hint="For example: 2025-2026.",
            pattern=re.compile(r"(19|20)\d\d-(19|20)\d\d"), problem="Enter the term as two years, such as 2025-2026",
        ),
    ] = ""
    office_bearers: Annotated[
        list[OfficeBearer],
        Items("Office bearers", item="office bearer", max=12, hint="The first one is shown large, in yellow."),
    ] = Field(default_factory=list)
    members: Annotated[list[Member], group("Executive committee members", "member")] = Field(default_factory=list)
    ex_officio: Annotated[list[Member], group("Ex officio", "ex officio member")] = Field(default_factory=list)
    co_opted: Annotated[list[Member], group("Co-opted members", "co-opted member")] = Field(default_factory=list)
    advisors: Annotated[list[Member], group("Advisors", "advisor")] = Field(default_factory=list)

    def people(self) -> int:
        return sum(len(group) for group in (self.office_bearers, self.members, self.ex_officio, self.co_opted, self.advisors))

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        if self.term and int(self.term[5:]) != int(self.term[:4]) + 1:
            return [(("term",), "The second year must follow the first, such as 2025-2026")]
        if publishing and not self.people():
            return [(("office_bearers",), "Add at least one person before publishing")]
        return []


def _people(data: dict[str, Any]) -> str:
    count = sum(len(value) for value in data.values() if isinstance(value, list))
    return "1 person" if count == 1 else f"{count} people"


register_page(
    Page(
        slug="about",
        title="About Us",
        description="The sections of the About Us page, in order.",
        path="/about",
        sections=(
            Section("legacy", "A Legacy of Creative Minds", "Introduction, photograph, benefits and contact", Legacy),
            Section("journey", "A Remarkable Journey", "Heading and text above the timeline", Journey),
            Section("past-presidents", "Past Presidents", "Heading above the film strip", PastPresidents),
            Section("executive-committee", "Executive Committee", "Heading above the committee lists", ExecutiveCommittee),
            Section("facilities", "Our Facilities", "The HUB: reasons, uses, tariff and booking", Facilities),
            Section("legendary-journey", "Legendary Journey", "Introduction and the year-by-year story", LegendaryJourney),
        ),
        collections=(
            Collection(
                key="milestones", label="Historical milestones", item="milestone", section="journey",
                description="The timeline in A Remarkable Journey. It plays in this order.",
                model=Milestone, title_field="year", summary=lambda data: data["description"],
            ),
            Collection(
                key="presidents", label="Presidents", item="president", section="past-presidents",
                description="The portraits in the Past Presidents film strip, in this order.",
                model=President, title_field="name", photo_field="photo", new_first=True,
                summary=lambda data: ", ".join(filter(None, (f"{data['start']}–{data['end']}".strip("–"), data["organisation"]))),
            ),
            Collection(
                key="committees", label="Committee years", item="committee year", section="executive-committee",
                description="One committee for each term, with its members. The website opens with the first one.",
                model=Committee, title_field="term", unique=True, new_first=True, summary=_people,
            ),
        ),
    )
)

"""The PGDA programme page: ten sections, and three collections whose records are saved,
ordered and published one by one.

Torn paper, mascot, animations and layout stay in the website's code. From 1024px most
sections have a fixed height, so the limits here are what still fits. Changing a field
needs the matching change in the website's `src/lib/cms/pgda.ts`.
"""

import re
from typing import Annotated

from pydantic import Field

from app.modules.content.fields import Heading, Items, Link, Media, MediaId, Path, SectionContent, Text
from app.modules.content.registry import Collection, Page, Section, register_page


PHONE = re.compile(r"\+?\d[\d ()-]{5,18}\d")
TARGETS = "A part of this page, such as #admissions or #curriculum, or another address."


def PageHeading(lines: int, line_max: int) -> Heading:
    # Long lines wrap on phones, so only the highlighted words, which do not, have a tighter limit.
    return Heading("Heading", lines=lines, line_max=line_max, plain_max=line_max, highlight_max=12, required=True)


# --- Sections --------------------------------------------------------------

class Hero(SectionContent):

    heading: Annotated[str, PageHeading(3, 20)] = ""
    intro: Annotated[str, Text("Introduction", max=260, multiline=True, required=True)] = ""
    primary_label: Annotated[str, Text("Yellow button", max=22, required=True)] = ""
    primary_link: Annotated[str, Link("Yellow button: link", required=True, hint=TARGETS)] = ""
    secondary_label: Annotated[str, Text("Dark button", max=22, required=True)] = ""
    secondary_link: Annotated[str, Link("Dark button: link", required=True, hint=TARGETS)] = ""
    portrait: Annotated[
        MediaId | None, Media("Portrait", required=True, hint="About as wide as it is high. A PNG with a transparent edge keeps the torn look.")
    ] = None


class Stat(SectionContent):

    value: Annotated[str, Text("Number", max=6, required=True, hint="For example: 25+.")] = ""
    label: Annotated[str, Text("Text", max=44, required=True)] = ""


class Stats(SectionContent):

    stats: Annotated[list[Stat], Items("Numbers", item="number", min=4, max=4, required=True)] = Field(default_factory=list)


class Feature(SectionContent):

    icon: Annotated[MediaId | None, Media("Icon", required=True, hint="Square. Shown on yellow.")] = None
    title: Annotated[str, Text("Title", max=34, required=True)] = ""
    text: Annotated[str, Text("Text", max=76, required=True)] = ""


class About(SectionContent):

    heading: Annotated[str, PageHeading(3, 21)] = ""
    text: Annotated[
        str, Text("Text", max=460, multiline=True, required=True, hint="Leave an empty line between paragraphs.")
    ] = ""
    features: Annotated[list[Feature], Items("Advantages", item="advantage", min=2, max=4, required=True)] = Field(default_factory=list)
    note_first: Annotated[str, Text("Handwritten note: first line", max=24, required=True)] = ""
    note_second: Annotated[str, Text("Handwritten note: second line", max=26, required=True)] = ""


class Industry(SectionContent):

    heading: Annotated[str, PageHeading(3, 20)] = ""
    text: Annotated[str, Text("Text", max=260, multiline=True, required=True)] = ""
    photo: Annotated[MediaId | None, Media("Photograph", required=True, hint="Landscape, about 4:3.")] = None


class Fact(SectionContent):

    value: Annotated[str, Text("Number", max=10, required=True, hint="For example: 40,000+tax.")] = ""
    title: Annotated[str, Text("Title", max=26, required=True)] = ""
    text: Annotated[str, Text("Text", max=76, required=True)] = ""


class Batch(SectionContent):

    heading: Annotated[str, PageHeading(2, 22)] = ""
    facts: Annotated[list[Fact], Items("Black cards", item="card", min=4, max=4, required=True)] = Field(default_factory=list)


class Execution(SectionContent):

    heading: Annotated[str, PageHeading(2, 22)] = ""
    text: Annotated[str, Text("Text", max=260, multiline=True, required=True)] = ""
    photo: Annotated[MediaId | None, Media("Photograph", required=True, hint="Landscape, about 3:2.")] = None


class Curriculum(SectionContent):

    heading: Annotated[str, PageHeading(2, 24)] = ""
    text: Annotated[str, Text("Text", max=300, multiline=True, required=True)] = ""
    note: Annotated[str, Text("Handwritten note on the green leaf", max=50, required=True)] = ""


class Faculty(SectionContent):

    heading: Annotated[str, PageHeading(2, 26)] = ""
    text: Annotated[str, Text("Text", max=240, multiline=True, required=True)] = ""


class Group(SectionContent):

    title: Annotated[str, Text("Title", max=42, required=True)] = ""
    text: Annotated[str, Text("Text", max=170, multiline=True, required=True)] = ""


THIRD_GROUP_MAX = 110


class Audience(SectionContent):

    heading: Annotated[str, PageHeading(2, 18)] = ""
    text: Annotated[str, Text("Text", max=220, multiline=True, required=True)] = ""
    groups: Annotated[list[Group], Items("Groups", item="group", max=3, hint=f"The third group's text sits above the form, so it can be {THIRD_GROUP_MAX} characters at most.", required=True)] = Field(default_factory=list)

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        if len(self.groups) > 2 and len(self.groups[2].text) > THIRD_GROUP_MAX:
            return [(("groups", 2, "text"), f"Use {THIRD_GROUP_MAX} characters or fewer here: this text sits just above the form")]
        return []


class Profile(SectionContent):

    label: Annotated[str, Text("Choice", max=60, required=True)] = ""


class Admissions(SectionContent):

    heading: Annotated[str, PageHeading(2, 16)] = ""
    text: Annotated[str, Text("Text", max=200, multiline=True, required=True)] = ""
    enquiry_label: Annotated[str, Text("Words above the phone button", max=36, required=True)] = ""
    phone: Annotated[str, Text("Phone number", max=20, required=True, pattern=PHONE, problem="Enter a phone number")] = ""
    form_title: Annotated[str, Text("Form: title", max=30, required=True)] = ""
    profile_label: Annotated[str, Text("Form: words in the profile list", max=26, required=True)] = ""
    profiles: Annotated[list[Profile], Items("Form: profiles to choose from", item="profile", max=8, required=True)] = Field(default_factory=list)
    submit_label: Annotated[str, Text("Form: button", max=18, required=True)] = ""


# --- Records ---------------------------------------------------------------

class Highlight(SectionContent):

    title: Annotated[str, Text("Title", max=34, required=True)] = ""
    text: Annotated[str, Text("Text", max=170, multiline=True, required=True)] = ""
    picture: Annotated[MediaId | None, Media("Picture", hint="Landscape, about 3:2. Optional.")] = None


class Topic(SectionContent):

    text: Annotated[str, Text("Topic", max=70, required=True)] = ""


class Module(SectionContent):

    title: Annotated[str, Text("Title", max=44, required=True)] = ""
    text: Annotated[str, Text("Short description", max=130, multiline=True, required=True)] = ""
    topics: Annotated[
        list[Topic], Items("Topics", item="topic", max=12, required=True, hint="Shown when a visitor opens the module.")
    ] = Field(default_factory=list)


class Mentor(SectionContent):

    name: Annotated[str, Text("Name", max=34, required=True)] = ""
    role: Annotated[
        str, Text("Position and company", max=60, required=True, hint="The website adds the full stop.")
    ] = ""
    module: Annotated[str, Text("Teaches", max=26, required=True, hint="For example: Brand Management.")] = ""
    photo: Annotated[MediaId | None, Media("Photograph", hint="Square. Without one, the card shows initials.")] = None


def _topics(data: dict) -> str:
    count = len(data["topics"])
    return "1 topic" if count == 1 else f"{count} topics"


register_page(
    Page(
        slug="pgda",
        title="PGDA",
        description="The Post Graduate Diploma in Advertising page, in order.",
        path="/pgda/2026-2027",
        sections=(
            Section("hero", "Opening", "Headline, introduction, buttons and portrait", Hero),
            Section("stats", "Numbers", "The green band with four numbers", Stats),
            Section("about", "About the programme", "Introduction, advantages and the handwritten note", About),
            Section("industry", "Learn with the industry", "Text and the light bulb photograph", Industry),
            Section("batch", "What makes the batch different", "Four black cards, with the programme highlights below", Batch),
            Section("execution", "Theory and execution", "Text and photograph", Execution),
            Section("curriculum", "Curriculum", "Heading and text above the modules", Curriculum),
            Section("faculty", "Faculty", "Heading and text above the mentors", Faculty),
            Section("audience", "Who should attend", "Text and up to three groups", Audience),
            Section("admissions", "Admissions", "Text, phone number and the enquiry form", Admissions),
        ),
        collections=(
            Collection(
                key="highlights", label="Programme highlights", item="highlight", section="batch",
                description="The yellow tabs under the black cards, numbered in this order. The first one is open.",
                # The row of tabs is full with six.
                model=Highlight, title_field="title", photo_field="picture", max=6,
                summary=lambda data: data["text"],
            ),
            Collection(
                key="modules", label="Curriculum modules", item="module", section="curriculum",
                description="The curriculum, numbered in this order, with the topics of each module.",
                model=Module, title_field="title", unique=True, max=30, summary=_topics,
            ),
            Collection(
                key="mentors", label="Faculty and mentors", item="mentor", section="faculty",
                description="The people in the faculty slider, in this order.",
                model=Mentor, title_field="name", photo_field="photo", max=40,
                summary=lambda data: " · ".join(filter(None, (data["role"], data["module"]))),
            ),
        ),
    )
)

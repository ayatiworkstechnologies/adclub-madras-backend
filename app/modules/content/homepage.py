"""The homepage. Copy, links and photographs are editable; artwork, layout and motion stay
in the website's code. Limits follow the approved design, whose text areas have a fixed size.

The events and gallery sections hold only their own copy. Their records belong to the
Events and Gallery collections.

Changing a field here needs the matching change in the website's `src/lib/cms/homepage.ts`.
"""

from typing import Annotated

from pydantic import Field

from app.modules.content.fields import Heading, Items, Link, Media, MediaId, SectionContent, Text
from app.modules.content.registry import Page, Section, register_page


PARAGRAPHS = "Leave an empty line between paragraphs."


class Hero(SectionContent):

    heading: Annotated[str, Heading("Heading", lines=4, line_max=14, required=True)] = ""
    description: Annotated[str, Text("Introduction", max=110, multiline=True, required=True)] = ""
    collage: Annotated[MediaId | None, Media("Collage", required=True, hint="Transparent PNG, 1520 × 804.")] = None


class HighlightCard(SectionContent):

    title: Annotated[str, Text("Title", max=16, required=True)] = ""
    subtitle: Annotated[str, Text("Subtitle", max=22, required=True)] = ""
    icon: Annotated[MediaId | None, Media("Icon", required=True, hint="Transparent PNG, light on dark paper.")] = None


class Heartbeat(SectionContent):

    heading: Annotated[str, Heading("Heading", lines=3, line_max=14, required=True)] = ""
    description: Annotated[str, Text("Introduction", max=210, multiline=True, required=True)] = ""
    editorial_text: Annotated[str, Text("Handwritten text", max=280, multiline=True, required=True)] = ""
    button_label: Annotated[str, Text("Button label", max=24, required=True)] = ""
    button_link: Annotated[str, Link("Button link", required=True)] = ""
    cards: Annotated[
        list[HighlightCard],
        Items("Cards", item="card", min=3, max=3, required=True, hint="The last card lies on top of the pile."),
    ] = Field(default_factory=list)
    outline_text: Annotated[str, Text("Large outlined line", max=12, required=True)] = ""


class AdvertisingDna(SectionContent):

    heading: Annotated[str, Heading("Heading", lines=1, line_max=16, required=True)] = ""
    text: Annotated[str, Text("Text", max=420, multiline=True, required=True, hint=PARAGRAPHS)] = ""
    photo: Annotated[MediaId | None, Media("Framed photograph", required=True, hint="Landscape. Cropped to the frame.")] = None
    caption: Annotated[str, Text("Handwritten caption", max=200, multiline=True, required=True)] = ""


class Maddys(SectionContent):

    heading: Annotated[str, Heading("Heading", lines=3, line_max=16, required=True)] = ""
    text: Annotated[str, Text("Text", max=340, multiline=True, required=True, hint=PARAGRAPHS)] = ""
    button_label: Annotated[str, Text("Button label", max=24, required=True)] = ""
    button_link: Annotated[str, Link("Button link", required=True)] = ""
    pencil: Annotated[
        MediaId | None,
        Media("Award pencil", required=True, hint="Transparent PNG, 1274 × 1140, in the same pose as the current one."),
    ] = None


class Education(SectionContent):

    heading: Annotated[str, Heading("Heading", lines=3, line_max=22, required=True)] = ""
    statement: Annotated[str, Text("Handwritten statement", max=60, required=True)] = ""
    text: Annotated[
        str,
        Text("Text", max=370, multiline=True, required=True, hint=f"{PARAGRAPHS} Single line breaks show on desktop only."),
    ] = ""
    photo: Annotated[MediaId | None, Media("Framed photograph", required=True, hint="Landscape. Cropped to the frame.")] = None
    button_label: Annotated[str, Text("Button label", max=24, required=True)] = ""
    button_link: Annotated[str, Link("Button link", required=True)] = ""


class ProgrammePhoto(SectionContent):

    title: Annotated[str, Text("Programme", max=12, required=True, hint="Printed under the photograph.")] = ""
    photo: Annotated[MediaId | None, Media("Photograph", required=True, hint="Landscape. Cropped to the frame.")] = None
    link: Annotated[str, Link("Link", hint="Makes the photograph clickable.")] = ""


class IndustryGrowth(SectionContent):

    heading: Annotated[str, Heading("Heading", lines=3, line_max=16, required=True)] = ""
    text: Annotated[str, Text("Text", max=440, multiline=True, required=True)] = ""
    button_label: Annotated[str, Text("Button label", max=24, required=True)] = ""
    button_link: Annotated[str, Link("Button link", required=True)] = ""
    caption: Annotated[str, Text("Handwritten caption", max=32, required=True)] = ""
    programmes: Annotated[
        list[ProgrammePhoto],
        Items("Programmes", item="programme", min=3, max=3, required=True, hint="Shown top left, right, then bottom."),
    ] = Field(default_factory=list)


class Membership(SectionContent):

    heading: Annotated[str, Heading("Heading", lines=3, line_max=19, plain_max=14, required=True)] = ""
    text: Annotated[str, Text("Text", max=370, multiline=True, required=True, hint=PARAGRAPHS)] = ""
    motto: Annotated[str, Text("Motto on the artwork", max=25, required=True)] = ""
    statement: Annotated[str, Text("Handwritten statement", max=92, multiline=True, required=True)] = ""
    photo: Annotated[MediaId | None, Media("Photograph", required=True, hint="Landscape. Cropped to the frame.")] = None
    button_label: Annotated[str, Text("First button label", max=24, required=True)] = ""
    button_link: Annotated[str, Link("First button link", required=True)] = ""
    second_button_label: Annotated[str, Text("Second button label", max=24, required=True)] = ""
    second_button_link: Annotated[str, Link("Second button link", required=True)] = ""


class UpcomingEvents(SectionContent):

    heading: Annotated[
        str, Heading("Heading", lines=1, line_max=16, required=True, hint="Shown when events are on now or coming up.")
    ] = ""
    # Content saved before this field existed gets the default, so nothing needs re-saving.
    recent_heading: Annotated[
        str,
        Heading(
            "Heading for recent events",
            lines=1,
            line_max=16,
            required=True,
            hint="Shown when no event is coming up, and the tickets show the latest past events.",
        ),
    ] = "Upcoming *Events.*"  # the owner's decision of 22 Dec 2026: the homepage always says "Upcoming"
    description: Annotated[str, Text("Introduction", max=130, multiline=True, required=True)] = ""
    button_label: Annotated[str, Text("Button label", max=24, required=True)] = ""
    button_link: Annotated[str, Link("Button link", required=True)] = ""
    empty_message: Annotated[
        str, Text("Message without events", max=140, multiline=True, required=True, hint="Shown when no event is published.")
    ] = ""


class Gallery(SectionContent):

    heading: Annotated[str, Heading("Heading", lines=2, line_max=21, required=True)] = ""
    description: Annotated[str, Text("Introduction", max=170, multiline=True, required=True)] = ""
    button_label: Annotated[str, Text("Button label", max=24, required=True)] = ""
    button_link: Annotated[str, Link("Button link", required=True)] = ""


register_page(
    Page(
        slug="homepage",
        title="Homepage",
        description="The sections of the website's front page, in order.",
        path="/",
        sections=(
            Section("hero", "Hero", "Opening heading, introduction and collage", Hero),
            Section("heartbeat", "Heartbeat of Creativity", "Introduction to the club and its three cards", Heartbeat),
            Section("advertising-dna", "Advertising DNA", "The club's story, with a framed photograph", AdvertisingDna),
            Section("maddys", "MADDYS", "The awards, with the golden pencil", Maddys),
            Section("education", "Advertising Education", "The PGDAM programme", Education),
            Section("industry-growth", "Grow with the Industry", "The community and three programme photographs", IndustryGrowth),
            Section("membership", "Membership", "Why to join, with two buttons", Membership),
            Section("upcoming-events", "Upcoming Events", "Heading and text around the event tickets", UpcomingEvents),
            Section("gallery", "Gallery Moments", "Heading and text around the photographs", Gallery),
        ),
    )
)

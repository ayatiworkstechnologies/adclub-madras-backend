"""The membership page (`/membership`): its banner, introduction, the four benefits and the
annual fees of each kind of membership. It is information only: joining, approval, renewal
and payment are not part of it.

Copy, fees, the banner artwork and the benefit icons are editable. The bubble and ticket
artwork, lettering, layout and motion stay in the website's code. Limits follow the approved
design, whose bubbles and tickets have a fixed size. Changing a field here needs the
matching change in the website's `src/lib/cms/membership.ts`.
"""

import re
from typing import Annotated

from pydantic import Field

from app.modules.content.fields import Heading, Items, Link, Media, MediaId, Path, SectionContent, Text
from app.modules.content.registry import Page, Section, register_page


PARAGRAPHS = "Leave an empty line between paragraphs."
RUPEES = re.compile(r"[1-9]\d{0,6}")
PERCENT = re.compile(r"\d{1,2}")


class Banner(SectionContent):

    eyebrow: Annotated[str, Text("Small heading", max=30, required=True)] = ""
    heading: Annotated[
        str, Text("Heading", max=29, multiline=True, required=True, hint="Two lines of up to 14 characters.")
    ] = ""
    tagline: Annotated[str, Text("Handwritten line", max=60, multiline=True, hint="Optional. Up to two short lines.")] = ""
    image: Annotated[
        MediaId | None, Media("Artwork", required=True, hint="PNG, 1440 × 600, from 768px wide screens up.")
    ] = None
    mobile_image: Annotated[
        MediaId | None, Media("Artwork on phones", required=True, hint="PNG, 420 × 600, below 768px.")
    ] = None

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        lines = [line for line in self.heading.split("\n") if line.strip()]
        if len(lines) > 2 or any(len(line) > 14 for line in lines):
            return [(("heading",), "Use at most two lines of 14 characters")]
        return []


class Intro(SectionContent):

    heading: Annotated[str, Heading("Heading", lines=1, line_max=24, plain_max=12, highlight_max=12, required=True)] = ""
    text: Annotated[str, Text("Text", max=600, multiline=True, required=True, hint=PARAGRAPHS)] = ""


class Benefit(SectionContent):

    title: Annotated[str, Text("Title", max=22, required=True)] = ""
    description: Annotated[str, Text("Text", max=124, multiline=True, required=True)] = ""
    icon: Annotated[MediaId | None, Media("Icon", required=True, hint="Transparent PNG, 130 × 87.")] = None


class Benefits(SectionContent):

    heading: Annotated[str, Heading("Heading", lines=2, line_max=16, plain_max=12, highlight_max=10, required=True)] = ""
    quote: Annotated[str, Text("Quote", max=300, multiline=True, required=True)] = ""
    benefits: Annotated[
        list[Benefit],
        Items(
            "Benefits", item="benefit", min=4, max=4, required=True,
            hint="Four, in the order of the bubbles: black, green, yellow, then charcoal. They are numbered 01 to 04.",
        ),
    ] = Field(default_factory=list)


class Tier(SectionContent):

    highlight: Annotated[str, Text("Yellow word", max=12, required=True, hint="Such as Corporate.")] = ""
    label: Annotated[str, Text("Rest of the title", max=12, required=True, hint="Such as Membership.")] = ""
    fee: Annotated[
        str, Text("Annual fee in rupees, before GST", max=7, required=True, pattern=RUPEES, problem="Enter the amount in whole rupees, such as 6000")
    ] = ""
    gst_rate: Annotated[
        str, Text("GST in percent", max=2, required=True, pattern=PERCENT, problem="Enter a whole number, such as 18")
    ] = ""
    eligibility: Annotated[
        str, Text("Who can join", max=160, multiline=True, hint="Optional. Shown under the ticket.")
    ] = ""


class Fees(SectionContent):

    heading: Annotated[str, Heading("Heading", lines=1, line_max=24, plain_max=18, highlight_max=10, required=True)] = ""
    period: Annotated[str, Text("Membership year", max=30, required=True, hint="Such as (April – March).")] = ""
    tiers: Annotated[
        list[Tier],
        Items("Memberships", item="membership", max=3, required=True, hint="The total with GST is worked out on the website."),
    ] = Field(default_factory=list)
    button_label: Annotated[str, Text("Button label", max=20, required=True)] = ""
    button_link: Annotated[str, Link("Button link", required=True)] = ""


register_page(
    Page(
        slug="membership",
        title="Membership",
        description="Why join, and the annual fees of each membership.",
        path="/membership",
        sections=(
            Section("banner", "Banner", "Heading, handwritten line and artwork", Banner),
            Section("united-by-creativity", "United by Creativity", "Introduction between the laurels", Intro),
            Section("why-become-a-member", "Why Become a Member?", "Quote and the four benefits", Benefits),
            Section("membership-fees", "Annual Membership Fees", "Membership year, fees and button", Fees),
        ),
    )
)

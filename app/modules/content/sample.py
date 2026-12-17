"""A page that exists only in development, to try the CMS and to copy from when
adding a real page. It uses every field type."""

from typing import Annotated

from pydantic import Field

from app.modules.content.fields import Choice, Items, Link, Media, MediaId, SectionContent, Text, Toggle
from app.modules.content.registry import Page, Section, register_page
from app.modules.media.model import MediaKind


class SampleHero(SectionContent):

    heading: Annotated[str, Text("Heading", max=80, required=True)] = ""
    introduction: Annotated[str, Text("Introduction", max=600, multiline=True, hint="Leave an empty line between paragraphs.")] = ""
    image: Annotated[MediaId | None, Media("Main image", required=True)] = None
    background: Annotated[str, Choice("Background", options=(("ivory", "Ivory"), ("yellow", "Yellow"), ("green", "Green")))] = "ivory"
    button_label: Annotated[str, Text("Button label", max=40)] = ""
    button_link: Annotated[str, Link("Button link", hint="For example /membership or https://example.com")] = ""


class SampleHighlight(SectionContent):

    title: Annotated[str, Text("Title", max=60, required=True)] = ""
    text: Annotated[str, Text("Text", max=240, multiline=True)] = ""
    image: Annotated[MediaId | None, Media("Image")] = None


class SampleHighlights(SectionContent):

    heading: Annotated[str, Text("Heading", max=80, required=True)] = ""
    highlights: Annotated[list[SampleHighlight], Items("Highlights", item="highlight", max=6, required=True)] = Field(default_factory=list)
    brochure: Annotated[MediaId | None, Media("Brochure", kind=MediaKind.DOCUMENT)] = None
    numbered: Annotated[bool, Toggle("Number the highlights")] = False


register_page(
    Page(
        slug="sample",
        title="Sample page",
        description="For trying out the editor. Exists in development only and is not on the website.",
        sections=(
            Section("hero", "Hero", "Opening heading, text and image", SampleHero),
            Section("highlights", "Highlights", "A short list with pictures", SampleHighlights),
        ),
    )
)

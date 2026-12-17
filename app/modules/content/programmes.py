"""#AdTalks, Sparks and Workshops. These pages have no approved design or copy yet, so each
has one plain section. Once there is a design, add its sections here and draw them in the
website's `ProgrammeSections.tsx`.
"""

from typing import Annotated

from app.modules.content.fields import SectionContent, Text
from app.modules.content.registry import Page, Section, register_page


class Overview(SectionContent):

    title: Annotated[str, Text("Page title", max=40, required=True)] = ""
    text: Annotated[
        str, Text("Text", max=2000, multiline=True, hint="Optional. Leave an empty line between paragraphs.")
    ] = ""


for slug, title in (("adtalks", "#AdTalks"), ("sparks", "Sparks"), ("workshops", "Workshops")):
    register_page(
        Page(
            slug=slug,
            title=title,
            description="Title and text. The designed sections follow once the design is approved.",
            path=f"/programmes/{slug}",
            sections=(Section("overview", "Overview", "Page title and text", Overview),),
        )
    )

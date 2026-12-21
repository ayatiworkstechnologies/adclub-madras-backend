"""The policy pages: Privacy Policy (`/privacy-policy`), Terms & Conditions (`/terms`) and
Refund and Cancellation (`/refund-cancellation`). Each is one section of the page `legal`,
saved and published on its own; the box of links beside each policy lists the published ones.
Banners and the text animations stay in the website's code.

Changing a field here needs the matching change in the website's `src/lib/cms/legal.ts`.
"""

import re
from typing import Annotated

from pydantic import Field

from app.modules.content.fields import Choice, Items, Link, Path, SectionContent, Text
from app.modules.content.registry import Page, Section, register_page
from app.modules.roles.permissions import PermissionCode


DOCUMENTS = (
    ("privacy-policy", "Privacy Policy", "/privacy-policy"),
    ("terms", "Terms & Conditions", "/terms"),
    ("refund-cancellation", "Refund and Cancellation", "/refund-cancellation"),
)
BLOCKS = (("paragraph", "Paragraph"), ("links", "Paragraph with links under it"), ("lines", "Bold lead, text and a column of links"))
SAFE = re.compile(r"(https?://|mailto:|tel:|/)")


class BlockLink(SectionContent):

    label: Annotated[str, Text("Text", max=80, required=True)] = ""
    link: Annotated[str, Link("Link", required=True, hint="mailto:…, tel:…, a page of this site or a full address.")] = ""


class Block(SectionContent):

    kind: Annotated[str, Choice("Kind", options=BLOCKS, required=True)] = "paragraph"
    lead: Annotated[str, Text("Bold lead", max=60, hint="Only for “Bold lead, text and a column of links”.")] = ""
    text: Annotated[str, Text("Text", max=1500, multiline=True, required=True)] = ""
    links: Annotated[list[BlockLink], Items("Links", item="link", min=0, max=4, hint="Not shown with a plain paragraph.")] = Field(
        default_factory=list
    )


class Part(SectionContent):

    heading: Annotated[str, Text("Heading", max=60, hint="Optional. The opening part has none; headed parts are numbered.")] = ""
    blocks: Annotated[list[Block], Items("Paragraphs", item="paragraph", max=20, required=True)] = Field(default_factory=list)


class Document(SectionContent):

    title: Annotated[str, Text("Title", max=40, required=True, hint="Also the label in the box of policy links.")] = ""
    effective_label: Annotated[str, Text("Date label", max=30, hint="Optional, such as “Effective date”.")] = ""
    effective_date: Annotated[str, Text("Date", max=30, hint="Optional. As it should read, such as “13th March 2017”.")] = ""
    parts: Annotated[list[Part], Items("Parts", item="part", max=20, required=True)] = Field(default_factory=list)

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        problems: list[tuple[Path, str]] = []
        if bool(self.effective_label) != bool(self.effective_date):
            problems.append((("effective_date",), "Fill in both the date and its label, or neither"))
        for i, part in enumerate(self.parts):
            for j, block in enumerate(part.blocks):
                at = ("parts", i, "blocks", j)
                if block.kind == "paragraph" and (block.links or block.lead):
                    problems.append(((*at, "kind"), "A plain paragraph has no lead or links. Choose another kind or remove them"))
                if block.kind != "paragraph" and publishing and not block.links:
                    problems.append(((*at, "links"), "Add at least one link"))
                if block.kind == "lines" and publishing and not block.lead:
                    problems.append(((*at, "lead"), "Add the bold lead"))
                if block.kind == "links" and block.lead:
                    problems.append(((*at, "lead"), "Only “Bold lead, text and a column of links” has a lead"))
                problems += [
                    ((*at, "links", k, "link"), "Use mailto:, tel:, a page of this site or https://")
                    for k, link in enumerate(block.links)
                    if link.link and not SAFE.match(link.link)
                ]
        return problems


class PolicyBox(SectionContent):

    title: Annotated[str, Text("Title", max=24, required=True, hint="Above the links to the policies, beside each one.")] = ""


register_page(
    Page(
        slug="legal",
        permission=PermissionCode.SETTINGS_MANAGE,
        title="Policies",
        description="Privacy Policy, Terms & Conditions, and Refund and Cancellation.",
        path="/privacy-policy",
        sections=(
            Section("policies", "Box of policy links", "The title above the links beside each policy", PolicyBox),
            *(Section(key, title, f"The policy at {path}", Document) for key, title, path in DOCUMENTS),
        ),
    )
)

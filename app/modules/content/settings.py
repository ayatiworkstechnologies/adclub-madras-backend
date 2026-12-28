"""Site settings: what every public page shares. The club's name and logo, the menu and its
groups of links, the footer, the contact details, social profiles and the default SEO.
Publishing any of it refreshes every page of the website.

Admin sign-in and the admin area never read these settings.

Changing a field here needs the matching change in the website's `src/lib/cms/settings.ts`.
"""

import re
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import Field

from app.modules.content.about import EMAIL, PHONE
from app.modules.content.fields import Items, Link, Media, MediaId, Path, SectionContent, Text, Toggle
from app.modules.content.registry import Page, Section, register_page
from app.modules.roles.permissions import PermissionCode


# --- Where links may lead --------------------------------------------------

# Public pages of this release. Records add their own pages under these prefixes.
SITE_PAGES = frozenset({
    "/", "/about", "/membership", "/events", "/gallery", "/careers", "/contact", "/press", "/headline",
    "/privacy-policy", "/terms", "/refund-cancellation", "/pgda/2026-2027",
    "/programmes/adtalks", "/programmes/sparks", "/programmes/workshops",
})
RECORD_PAGES = re.compile(r"/(events|gallery)/[a-z0-9]+(-[a-z0-9]+)*")
# Not part of this release, or not for the public
DEFERRED = re.compile(r"/(login|member|admin|cms-preview|maddys|programmes|events/register)(/.*)?")
SOCIAL_HOSTS = {"linkedin": ("linkedin.com",), "instagram": ("instagram.com",)}


def link_problem(link: str) -> str | None:
    """Why a menu or footer link cannot be used, or None. Links go to a page of the website
    (optionally with #part) or to another site over https or http."""

    if not link:
        return None
    if link.startswith(("https://", "http://")):
        return None if urlsplit(link).hostname else "Enter a full address, starting https://"
    if not link.startswith("/"):
        return "Use a page of this site (/about) or a full address (https://…)"
    path = urlsplit(link).path.rstrip("/") or "/"
    if DEFERRED.fullmatch(path) and path not in SITE_PAGES:
        return "This page is not part of the public website"
    if path not in SITE_PAGES and not RECORD_PAGES.fullmatch(path):
        return "There is no such page on the website"
    return None


def _links(rows: list, at: Path) -> list[tuple[Path, str]]:
    return [((*at, i, "link"), problem) for i, row in enumerate(rows) if (problem := link_problem(row.link))]


# --- Sections --------------------------------------------------------------

class Identity(SectionContent):

    name: Annotated[str, Text("Club name", max=60, required=True, hint="Used in page titles, the footer and the copyright line.")] = ""
    tagline: Annotated[str, Text("Tagline", max=80, required=True, hint="Shown under the logo in the footer.")] = ""
    logo: Annotated[
        MediaId | None,
        Media("Logo", hint="Optional. Empty shows the club's drawn logo with its animation. A transparent PNG, about 3 : 2."),
    ] = None
    favicon: Annotated[
        MediaId | None, Media("Browser tab icon", hint="Optional. Square PNG, at least 192 × 192. Empty keeps the current icon.")
    ] = None


class MenuLink(SectionContent):

    label: Annotated[str, Text("Label", max=30, required=True)] = ""
    link: Annotated[str, Link("Link", required=True, hint="A page of this site (/events) or a full address.")] = ""
    visible: Annotated[bool, Toggle("Show this link")] = True


class LinkGroup(SectionContent):

    title: Annotated[str, Text("Group title", max=24, required=True)] = ""
    links: Annotated[list[MenuLink], Items("Links", item="link", max=6, required=True)] = Field(default_factory=list)


class Header(SectionContent):

    contact_label: Annotated[str, Text("Top bar button", max=16, required=True)] = ""
    contact_link: Annotated[str, Link("Top bar button link", required=True)] = ""
    # Shown before the top bar button; in the menu on phones. Content saved before it existed gets these.
    member_label: Annotated[str, Text("Member login button", max=16, hint="Optional. Beside the top bar button. Empty hides it.")] = "Member Login"
    member_link: Annotated[str, Link("Member login button link", hint="Where it leads, usually /login.")] = "/login"
    menu_label: Annotated[str, Text("Menu button", max=10, required=True)] = ""
    close_label: Annotated[str, Text("Menu button while open", max=10, required=True)] = ""
    links: Annotated[
        list[MenuLink], Items("Main links", item="link", max=12, required=True, hint="Large links in the menu, in this order.")
    ] = Field(default_factory=list)
    groups: Annotated[
        list[LinkGroup],
        Items("Link groups", item="group", min=2, max=2, required=True, hint="Beside the main links in the menu, and as footer columns."),
    ] = Field(default_factory=list)
    contact_title: Annotated[str, Text("Contact details title", max=24, required=True)] = ""
    tagline: Annotated[str, Text("Handwritten line", max=40, required=True)] = ""

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        problems = _links(self.links, ("links",))
        for i, group in enumerate(self.groups):
            problems += _links(group.links, ("groups", i, "links"))
        if (problem := link_problem(self.contact_link)):
            problems.append((("contact_link",), problem))
        if self.member_label and not self.member_link:
            problems.append((("member_link",), "Add a link, or empty the button's label to hide it"))
        # The sign-in page is the one private page a public link may lead to, and only from here.
        elif self.member_link and urlsplit(self.member_link).path.rstrip("/") != "/login" and (problem := link_problem(self.member_link)):
            problems.append((("member_link",), problem))
        if publishing and not any(link.visible for link in self.links):
            problems.append((("links",), "Show at least one link"))
        return problems


class FooterLink(SectionContent):

    label: Annotated[str, Text("Label", max=30, required=True)] = ""
    link: Annotated[str, Link("Link", required=True)] = ""


class Footer(SectionContent):

    quick_links_title: Annotated[str, Text("First column title", max=24, required=True)] = ""
    quick_links: Annotated[
        list[MenuLink], Items("First column links", item="link", max=10, required=True, hint="The other columns are the menu's link groups.")
    ] = Field(default_factory=list)
    address_title: Annotated[str, Text("Address title", max=24, required=True)] = ""
    button_label: Annotated[str, Text("Button", max=16, required=True)] = ""
    button_link: Annotated[str, Link("Button link", required=True)] = ""
    copyright_year: Annotated[
        str, Text("Copyright year", max=4, required=True, pattern=re.compile(r"(19|20)\d\d"), problem="Enter a year")
    ] = ""
    legal_links: Annotated[
        list[FooterLink], Items("Policy links", item="link", max=3, required=True, hint="On the green strip. Three fit.")
    ] = Field(default_factory=list)
    credit: Annotated[str, Text("Credit", max=60, hint="Optional. Right of the green strip.")] = ""

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        problems = _links(self.quick_links, ("quick_links",)) + _links(self.legal_links, ("legal_links",))
        if (problem := link_problem(self.button_link)):
            problems.append((("button_link",), problem))
        return problems


class Phone(SectionContent):

    number: Annotated[str, Text("Number", max=20, required=True, pattern=PHONE, problem="Enter a phone number")] = ""


class OtherEmail(SectionContent):

    address: Annotated[str, Text("Email address", max=120, required=True, pattern=EMAIL, problem="Enter a full email address")] = ""


class Contact(SectionContent):

    address: Annotated[
        str, Text("Address", max=120, multiline=True, required=True, hint="Two lines, as in the footer.")
    ] = ""
    phones: Annotated[
        list[Phone], Items("Phone numbers", item="number", max=4, required=True, hint="Landlines first. The Contact page lists mobiles first.")
    ] = Field(default_factory=list)
    email: Annotated[
        str, Text("Main email", max=120, required=True, pattern=EMAIL, problem="Enter a full email address", hint="In the menu and footer.")
    ] = ""
    other_emails: Annotated[
        list[OtherEmail], Items("Other emails", item="email", min=0, max=3, hint="Listed before the main one on the Contact page.")
    ] = Field(default_factory=list)
    pan: Annotated[
        str, Text("PAN", max=10, pattern=re.compile(r"[A-Z]{5}\d{4}[A-Z]"), problem="Enter a PAN, such as AAAAA1234A")
    ] = ""
    gst: Annotated[
        str, Text("GSTIN", max=15, pattern=re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z]"), problem="Enter a 15-character GSTIN")
    ] = ""

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        lines = [line for line in self.address.split("\n") if line.strip()]
        return [(("address",), "Use one or two lines")] if len(lines) > 2 else []


class Social(SectionContent):

    linkedin: Annotated[str, Link("LinkedIn page", hint="Optional. https://www.linkedin.com/… Without it the icon is shown without a link.")] = ""
    instagram: Annotated[str, Link("Instagram profile", hint="Optional. https://www.instagram.com/…")] = ""

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        problems = []
        for name, hosts in SOCIAL_HOSTS.items():
            value = getattr(self, name)
            host = (urlsplit(value).hostname or "") if value.startswith("https://") else ""
            if value and not any(host == h or host.endswith("." + h) for h in hosts):
                problems.append(((name,), f"Enter an address on {hosts[0]}, starting https://"))
        return problems


class GalleryPeriod(SectionContent):

    hide_older: Annotated[
        bool,
        Toggle(
            "Hide older albums from the website",
            hint="Off shows every published album. On hides older ones from the gallery, their own pages and the homepage. "
            "Nothing is deleted: they stay in the CMS and come back when this is off.",
        ),
    ] = False
    years: Annotated[
        str,
        Text(
            "Years to show", max=2, required=True, pattern=re.compile(r"[1-9]|[1-4]\d|50"), problem="Enter a whole number of years, from 1 to 50",
            hint="Counted back from today, by the album's date.",
        ),
    ] = "2"


register_page(
    Page(
        slug="settings",
        permission=PermissionCode.SETTINGS_MANAGE,
        title="Site settings",
        description="Club identity, menu, footer, contact details, social links and default SEO, shared by every page.",
        path="/",
        sections=(
            Section("identity", "Club identity", "Name, tagline, logo and browser tab icon", Identity),
            Section("header", "Header and menu", "Top bar button, menu links and link groups", Header),
            Section("footer", "Footer", "Columns, button, copyright, policy links and credit", Footer),
            Section("contact", "Contact details", "Address, phones, emails, PAN and GSTIN, wherever the site shows them", Contact),
            Section("social", "Social links", "LinkedIn and Instagram", Social),
            Section("gallery-period", "Gallery period", "Whether albums older than some years leave the website", GalleryPeriod),
        ),
    )
)

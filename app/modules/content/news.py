"""News: the Press Release page (`/press`), articles about the club on other sites, and the
Headline page (`/headline`), the club's newsletter issues as PDFs. Each article and issue is
saved, previewed and published on its own. Banner artwork stays in the website's code.

Changing a field here needs the matching change in the website's `src/lib/cms/news.ts`.
"""

import re
from datetime import date
from typing import Annotated, Any

from app.modules.media.model import MediaKind
from app.modules.content.events import DATE
from app.modules.content.fields import Heading, Link, Media, MediaId, Path, SectionContent, Text
from app.modules.content.registry import Collection, Page, Section, register_page


YEAR = re.compile(r"(19|20)\d\d")


def _real_date(value: str, path: Path) -> list[tuple[Path, str]]:
    try:
        value and date.fromisoformat(value)
    except ValueError:
        return [(path, "This date does not exist")]
    return []


# --- Press Release -------------------------------------------------------------

class PressList(SectionContent):

    heading: Annotated[str, Heading("Heading", lines=2, line_max=22, plain_max=16, highlight_max=12, required=True)] = ""
    text: Annotated[str, Text("Text", max=300, multiline=True, required=True)] = ""
    search_placeholder: Annotated[str, Text("Search box hint", max=40, required=True)] = ""
    button_label: Annotated[str, Text("Button on each card", max=20, required=True)] = ""
    empty_message: Annotated[str, Text("When nothing matches", max=120, required=True)] = ""


class Article(SectionContent):

    title: Annotated[str, Text("Headline", max=200, required=True)] = ""
    publisher: Annotated[str, Text("Publisher or byline", max=60, required=True, hint="Such as afaqs or MN4U Bureau.")] = ""
    link: Annotated[str, Link("Article address", required=True, hint="The article on the publisher's site, https://…")] = ""
    published_on: Annotated[
        str, Text("Date", max=10, input="date", pattern=DATE, problem="Enter a date", hint="Optional when the publisher shows none.")
    ] = ""
    year: Annotated[
        str, Text("Year", max=4, required=True, pattern=YEAR, problem="Enter a year, such as 2026", hint="The year filter on the page uses it.")
    ] = ""

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        errors = _real_date(self.published_on, ("published_on",))
        if self.link and not self.link.startswith(("https://", "http://")):
            errors.append((("link",), "Enter the full address of the article, starting https://"))
        if self.published_on and self.year and not errors and self.published_on[:4] != self.year:
            errors.append((("year",), "Use the year of the date"))
        return errors


def _article_order(data: dict[str, Any]) -> str:
    # Articles without a date come first within their year, as on the old site.
    return data["published_on"] or f"{data['year']}-99"


register_page(
    Page(
        slug="press",
        title="Press Release",
        description="Articles about the club in the industry press.",
        path="/press",
        sections=(Section("list", "Articles", "Heading, text and labels above the articles", PressList),),
        collections=(
            Collection(
                key="articles", label="Articles", item="article", section="list",
                description="Every article, newest first. Each card links to the publisher's site.",
                model=Article, title_field="title", max=2000, unique=True, unique_field="link",
                summary=lambda data: " · ".join(filter(None, (data["publisher"], data["published_on"] or data["year"]))),
                sort=_article_order, newest_first=True,
                facts=lambda data, _now: {"year": data["year"]},
            ),
        ),
    )
)


# --- Headline ------------------------------------------------------------------

class Newsletters(SectionContent):

    heading: Annotated[str, Heading("Heading", lines=1, line_max=20, plain_max=16, highlight_max=16, required=True)] = ""
    search_placeholder: Annotated[str, Text("Search box hint", max=40, required=True)] = ""
    preview_label: Annotated[str, Text("Preview button", max=16, required=True)] = ""
    download_label: Annotated[str, Text("Download button", max=16, required=True)] = ""
    unavailable_label: Annotated[str, Text("When an issue has no PDF", max=30, required=True)] = ""
    empty_message: Annotated[str, Text("When nothing matches", max=120, required=True)] = ""


class Issue(SectionContent):

    title: Annotated[str, Text("Title", max=60, required=True)] = ""
    issue_date: Annotated[
        str, Text("Issue month", max=10, input="date", required=True, pattern=DATE, problem="Enter a date",
                  hint="Any day of the month. The page shows the month and year.")
    ] = ""
    pdf: Annotated[MediaId | None, Media("PDF", kind=MediaKind.DOCUMENT, hint="Optional. Without one the issue says the PDF is not available.")] = None

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        return _real_date(self.issue_date, ("issue_date",))


register_page(
    Page(
        slug="headline",
        title="Headline",
        description="The club newsletter: every issue as a PDF.",
        path="/headline",
        sections=(Section("list", "Newsletters", "Heading and labels above the issues", Newsletters),),
        collections=(
            Collection(
                key="issues", label="Issues", item="issue", section="list",
                description="Every issue, newest first. The page shows one year at a time.",
                model=Issue, title_field="title", max=1000,
                summary=lambda data: data["issue_date"][:7],
                sort=lambda data: data["issue_date"], newest_first=True,
                facts=lambda data, _now: {"year": data["issue_date"][:4]},
            ),
        ),
    )
)

"""The careers page (`/careers`): its introduction, the job board's copy, and the job listings,
each saved, previewed and published on its own. Listings are entered by the club's staff.
What companies send with the public "Post a Job" form arrives under Enquiries, for staff to check.

Changing a field here needs the matching change in the website's `src/lib/cms/careers.ts`.
"""

from datetime import date
from typing import Annotated, Any

from app.modules.content.about import EMAIL
from app.modules.content.events import DATE
from app.modules.content.fields import Choice, Heading, Link, Media, MediaId, Path, SectionContent, Text, Toggle
from app.modules.content.registry import Collection, Page, Section, register_page


JOB_TYPES = (("Full Time", "Full time"), ("Part Time", "Part time"), ("Internship", "Internship"))


class Intro(SectionContent):

    heading: Annotated[
        str, Heading("Heading", lines=4, line_max=16, plain_max=16, highlight_max=10, required=True)
    ] = ""
    text: Annotated[str, Text("Text", max=260, multiline=True, required=True)] = ""


class Board(SectionContent):

    title: Annotated[str, Text("Title", max=24, required=True)] = ""
    subtitle: Annotated[str, Text("Subtitle", max=60, required=True)] = ""
    empty_title: Annotated[str, Text("When there are no jobs: title", max=40, required=True)] = ""
    empty_text: Annotated[str, Text("When there are no jobs: text", max=140, required=True)] = ""
    apply_label: Annotated[str, Text("Apply button", max=16, required=True)] = ""


class Job(SectionContent):

    title: Annotated[str, Text("Role", max=100, required=True)] = ""
    company_name: Annotated[str, Text("Company", max=80, required=True)] = ""
    location: Annotated[str, Text("Location", max=60, required=True)] = ""
    job_type: Annotated[str, Choice("Type", options=JOB_TYPES, required=True)] = "Full Time"
    posted_on: Annotated[
        str, Text("Posted on", max=10, input="date", required=True, pattern=DATE, problem="Enter a date", hint="Newest jobs are listed first.")
    ] = ""
    description: Annotated[str, Text("Description", max=600, multiline=True, required=True, hint="The card shows the first three lines.")] = ""
    application_email: Annotated[
        str, Text("Applications go to", max=120, required=True, pattern=EMAIL, problem="Enter a full email address")
    ] = ""
    website: Annotated[str, Link("Company website", hint="Optional. A full address, https://…")] = ""
    logo: Annotated[MediaId | None, Media("Company logo", hint="Optional. Square, shown at 48 × 48.")] = None
    members_only: Annotated[
        bool, Toggle("Members only", hint="Never shown on the public website, even when published. Kept for the Member Portal.")
    ] = False

    def check(self, publishing: bool) -> list[tuple[Path, str]]:
        errors: list[tuple[Path, str]] = []
        if self.posted_on:
            try:
                date.fromisoformat(self.posted_on)
            except ValueError:
                errors.append((("posted_on",), "This date does not exist"))
        if self.website and not self.website.startswith(("https://", "http://")):
            errors.append((("website",), "Enter a full address, starting https://"))
        return errors


def _summary(data: dict[str, Any]) -> str:
    members = "Members only" if data["members_only"] else ""
    return " · ".join(filter(None, (data["company_name"], data["location"], data["job_type"], data["posted_on"], members)))


register_page(
    Page(
        slug="careers",
        title="Careers",
        description="The careers page and its job listings.",
        path="/careers",
        sections=(
            Section("intro", "Introduction", "Heading and text above the job board", Intro),
            Section("jobs", "Latest Jobs", "The job board's title and its empty message", Board),
        ),
        collections=(
            Collection(
                key="listings", label="Job listings", item="job", section="jobs",
                description="Openings from member companies, newest first.",
                model=Job, title_field="title", photo_field="logo", max=500, summary=_summary,
                sort=lambda data: data["posted_on"], newest_first=True,
                facts=lambda data, _now: {"type": data["job_type"], "audience": "members" if data["members_only"] else "everyone"},
                filters=(
                    ("type", "Type", JOB_TYPES),
                    ("audience", "Shown to", (("everyone", "Everyone"), ("members", "Members only"))),
                ),
                is_public=lambda data: not data["members_only"],
            ),
        ),
    )
)

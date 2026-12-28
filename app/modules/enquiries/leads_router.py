"""PGDA leads and campaign reports in the CMS. Mounted on the admin router, which already
requires `admin.access`. Reading needs `enquiries.view`; changing a lead, and exporting the
leads' personal details, need `enquiries.manage`."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.common.spreadsheet import csv_bytes, xlsx_bytes
from app.modules.auth.dependencies import CurrentUser, DbSession, require_permission
from app.modules.auth.service import utc_now
from app.modules.enquiries import leads
from app.modules.enquiries.model import Enquiry, LeadStatus
from app.modules.enquiries.router import no_store
from app.modules.enquiries.schemas import CampaignReport, FilterChoices, LeadDetail, LeadPage, LeadUpdate, NewLeadNote, StaffMember
from app.modules.roles.permissions import PermissionCode


router = APIRouter(
    prefix="/pgda",
    dependencies=[Depends(require_permission(PermissionCode.ENQUIRIES_VIEW)), Depends(no_store)],
)
managers_only = [Depends(require_permission(PermissionCode.ENQUIRIES_MANAGE))]

Format = Literal["csv", "xlsx"]
TYPES = {"csv": "text/csv; charset=utf-8", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
Text = Annotated[str, Query(max_length=100)]


def lead_filters(
    search: Text = "",
    lead_status: LeadStatus | None = None,
    source: Text = "",
    campaign: Text = "",
    assigned: Annotated[str, Query(max_length=20)] = "",
    date_from: date | None = None,
    date_to: date | None = None,
) -> leads.LeadFilters:
    return leads.LeadFilters(search, lead_status, source, campaign, assigned, date_from, date_to)


Filters = Annotated[leads.LeadFilters, Depends(lead_filters)]


def get_lead(enquiry_id: int, db: DbSession) -> Enquiry:
    lead = leads.get_lead(db, enquiry_id)
    if lead is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="This lead was deleted")
    return lead


Found = Annotated[Enquiry, Depends(get_lead)]


def download(content: bytes, kind: Format, name: str) -> Response:
    stamp = utc_now().strftime("%Y-%m-%d")
    return Response(
        content,
        media_type=TYPES[kind],
        headers={"Content-Disposition": f'attachment; filename="{name}-{stamp}.{kind}"', "Cache-Control": "no-store"},
    )


@router.get("/leads")
def list_leads(
    db: DbSession,
    filters: Filters,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> LeadPage:
    return leads.list_leads(db, filters, page, page_size)


@router.get("/leads/export", dependencies=managers_only)
def export_leads(db: DbSession, identity: CurrentUser, filters: Filters, format: Format = "csv") -> Response:
    """Every lead that matches the filters (up to 10,000), newest first."""
    rows = leads.export_rows(db, identity, filters, format)
    if format == "csv":
        return download(csv_bytes(leads.LEAD_COLUMNS, rows), format, "pgda-leads")
    return download(xlsx_bytes([("PGDA leads", leads.LEAD_COLUMNS, rows)]), format, "pgda-leads")


@router.get("/leads/{enquiry_id}")
def read_lead(lead: Found, db: DbSession) -> LeadDetail:
    return leads.detail(db, lead)


@router.patch("/leads/{enquiry_id}", dependencies=managers_only)
def update_lead(lead: Found, changes: LeadUpdate, identity: CurrentUser, db: DbSession) -> LeadDetail:
    try:
        return leads.update(db, identity, lead, changes)
    except leads.NotAStaffMember:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Choose someone who can see enquiries") from None


@router.post("/leads/{enquiry_id}/notes", status_code=status.HTTP_201_CREATED, dependencies=managers_only)
def add_note(lead: Found, note: NewLeadNote, identity: CurrentUser, db: DbSession) -> LeadDetail:
    return leads.add_note(db, identity, lead, note.body)


@router.get("/staff")
def list_staff(db: DbSession) -> list[StaffMember]:
    return leads.staff(db)


@router.get("/filters")
def filter_choices(db: DbSession) -> FilterChoices:
    return leads.choices(db)


def _period(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The start date is after the end date")


@router.get("/reports")
def campaign_report(
    db: DbSession,
    date_from: date | None = None,
    date_to: date | None = None,
    source: Text = "",
    campaign: Text = "",
) -> CampaignReport:
    _period(date_from, date_to)
    return leads.report(db, date_from, date_to, source, campaign)


@router.get("/reports/export")
def export_report(
    db: DbSession,
    identity: CurrentUser,
    date_from: date | None = None,
    date_to: date | None = None,
    source: Text = "",
    campaign: Text = "",
    format: Format = "xlsx",
) -> Response:
    """Counts only: no personal details."""
    _period(date_from, date_to)
    report = leads.report(db, date_from, date_to, source, campaign)
    sheets = leads.report_sheets(report, source, campaign)
    if format == "xlsx":
        return download(xlsx_bytes(sheets), format, "pgda-campaign-report")
    # One CSV: each table under its own heading row.
    rows: list[list] = []
    for name, header, body in sheets:
        rows += [[name], header, *body, []]
    return download(csv_bytes([f"PGDA campaign report, generated {leads.local_moment(utc_now())} IST"], rows), format, "pgda-campaign-report")

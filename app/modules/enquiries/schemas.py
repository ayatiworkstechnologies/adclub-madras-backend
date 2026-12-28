import re
from datetime import date
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from pydantic_core import PydanticCustomError

from app.common.schemas import UtcDatetime
from app.modules.enquiries.model import META_ID_MAX, UTM_MAX, EnquirySource, EnquiryStatus, LeadStatus


_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f  \ud800-\udfff]")
_WEB_ADDRESS = re.compile(r"https?:|www\.|[<>]", re.IGNORECASE)
# 8 digits is the shortest international number, 15 the longest
_MOBILE = re.compile(r"\+[1-9]\d{7,14}|0?\d{10}")


def _line(value: str) -> str:
    return " ".join(_CONTROL.sub(" ", value).split())


class PgdaEnquiry(BaseModel):

    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=80)
    mobile: str = Field(max_length=30)
    email: EmailStr = Field(max_length=255)
    profile: str = Field(max_length=60)

    # Signs of a robot: a field people cannot see, and how long the form was open.
    website: str = Field(default="", max_length=500)
    seconds: float = Field(default=0, ge=0, le=10_000_000)

    # The campaign the visitor came from: the UTM parameters of the link they arrived by, kept
    # by the website until the form is sent. Never a reason to refuse an enquiry: anything odd
    # is cleaned or cut short instead.
    utm_source: str = ""
    utm_medium: str = ""
    utm_campaign: str = ""
    utm_content: str = ""
    utm_term: str = ""

    @field_validator("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", mode="before")
    @classmethod
    def a_campaign_value(cls, value: object) -> str:
        if not isinstance(value, str):
            return ""
        return _line(value.replace("<", " ").replace(">", " "))[:UTM_MAX].strip()

    # The Meta campaign, ad set and ad, filled in by Meta in the ad's link. Only IDs are kept:
    # digits, nothing that could identify the visitor. Anything else is dropped, not refused.
    meta_campaign_id: str = ""
    meta_adset_id: str = ""
    meta_ad_id: str = ""

    @field_validator("meta_campaign_id", "meta_adset_id", "meta_ad_id", mode="before")
    @classmethod
    def a_meta_id(cls, value: object) -> str:
        if not isinstance(value, str):
            return ""
        value = value.strip()
        return value if value.isascii() and value.isdecimal() and len(value) <= META_ID_MAX else ""

    @field_validator("name")
    @classmethod
    def a_name(cls, value: str) -> str:
        value = _line(value)
        if len(value) < 2 or not any(c.isalpha() for c in value) or _WEB_ADDRESS.search(value):
            raise PydanticCustomError("name", "Enter your full name")
        return value

    @field_validator("mobile")
    @classmethod
    def a_mobile_number(cls, value: str) -> str:
        value = re.sub(r"[\s().-]", "", value)
        if not value.isascii() or not _MOBILE.fullmatch(value):
            raise PydanticCustomError("mobile", "Enter a valid mobile number")
        return value

    @field_validator("email")
    @classmethod
    def lower_case(cls, value: str) -> str:
        return value.lower()

    @field_validator("profile")
    @classmethod
    def a_choice(cls, value: str) -> str:
        value = _line(value)
        if not value or _WEB_ADDRESS.search(value):
            raise PydanticCustomError("profile", "Choose your profile")
        return value


# Any number a person can be reached on, landlines included: 7 to 15 digits
_PHONE = re.compile(r"\+?\d{7,15}")
_LINKS = re.compile(r"https?://|www\.", re.IGNORECASE)


class ContactEnquiry(BaseModel):

    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=80)
    company: str = Field(default="", max_length=120)
    email: EmailStr = Field(max_length=255)
    phone: str = Field(max_length=30)
    message: str = Field(max_length=2000)

    # Signs of a robot, as on the PGDA form
    website: str = Field(default="", max_length=500)
    seconds: float = Field(default=0, ge=0, le=10_000_000)

    name_is_a_name = field_validator("name")(PgdaEnquiry.a_name.__func__)
    lower_case = field_validator("email")(PgdaEnquiry.lower_case.__func__)

    @field_validator("company")
    @classmethod
    def a_company(cls, value: str) -> str:
        value = _line(value)
        if _WEB_ADDRESS.search(value):
            raise PydanticCustomError("company", "Enter the company name only")
        return value

    @field_validator("phone")
    @classmethod
    def a_phone_number(cls, value: str) -> str:
        value = re.sub(r"[\s().-]", "", value)
        if not value.isascii() or not _PHONE.fullmatch(value):
            raise PydanticCustomError("phone", "Enter a valid contact number")
        return value

    @field_validator("message")
    @classmethod
    def a_message(cls, value: str) -> str:
        value = value.replace("\r\n", "\n").replace("\r", "\n")
        value = "\n".join(" ".join(_CONTROL.sub(" ", line).split()) for line in value.split("\n"))
        value = re.sub(r"\n{3,}", "\n\n", value).strip()
        if len(value) < 10:
            raise PydanticCustomError("message", "Enter at least 10 characters")
        if "<" in value and ">" in value or len(_LINKS.findall(value)) > 2:
            raise PydanticCustomError("message", "Leave out web code and keep to two links at most")
        return value


_WEB_PAGE = re.compile(r"https?://[^\s/?#<>]+\.[^\s<>]+", re.IGNORECASE)


class JobSubmission(BaseModel):
    """The Post a Job form on the Careers page. The names are those of its fields."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr = Field(max_length=255)
    job_title: str = Field(max_length=60)
    location: str = Field(max_length=60)
    phoneNo: str = Field(max_length=30)
    application_email: EmailStr = Field(max_length=255)
    company_name: str = Field(max_length=80)
    job_type: Literal["Full Time", "Part Time", "Internship"]
    description: str = Field(max_length=4000)
    website: str = Field(default="", max_length=300)
    tagline: str = Field(default="", max_length=150)
    video: str = Field(default="", max_length=300)
    twitter_username: str = Field(default="", max_length=50)

    # Signs of a robot. `website` is a real field here, so the hidden one has another name.
    fax: str = Field(default="", max_length=500)
    seconds: float = Field(default=0, ge=0, le=10_000_000)

    lower_case = field_validator("email", "application_email")(PgdaEnquiry.lower_case.__func__)
    a_phone_number = field_validator("phoneNo")(ContactEnquiry.a_phone_number.__func__)
    a_description = field_validator("description")(ContactEnquiry.a_message.__func__)

    @field_validator("job_title", "location", "company_name")
    @classmethod
    def a_line(cls, value: str) -> str:
        value = _line(value)
        if len(value) < 2 or _WEB_ADDRESS.search(value):
            raise PydanticCustomError("line", "Enter this in plain words")
        return value

    @field_validator("tagline", "twitter_username")
    @classmethod
    def an_optional_line(cls, value: str) -> str:
        return _line(value)

    @field_validator("website", "video")
    @classmethod
    def a_web_page(cls, value: str) -> str:
        value = value.strip()
        if value and not _WEB_PAGE.fullmatch(value):
            raise PydanticCustomError("web_page", "Enter a full address, starting with https://")
        return value

    def details(self) -> str:
        """For the people who read it: what the enquiry has no column for, one per line."""
        lines = (
            ("Job type", self.job_type), ("Location", self.location), ("Applications to", self.application_email),
            ("Website", self.website), ("Tagline", self.tagline), ("Video", self.video), ("Twitter", self.twitter_username),
        )
        return "\n".join(f"{label}: {value}" for label, value in lines if value) + f"\n\n{self.description}"


_LISTING_FIELDS = {
    "Job type": "job_type", "Location": "location", "Applications to": "application_email", "Website": "website",
}


def read_details(message: str) -> dict[str, str]:
    """The reverse of `JobSubmission.details`, under the names of the careers listing's fields."""
    lines, _, description = message.partition("\n\n")
    found = {"description": description}
    for line in lines.split("\n"):
        label, _, value = line.partition(": ")
        if label in _LISTING_FIELDS:
            found[_LISTING_FIELDS[label]] = value
    return found


class EnquiryReceived(BaseModel):

    received: bool = True


class JobState(StrEnum):

    WAITING = "waiting"  # nobody has decided yet
    DRAFT = "draft"  # a listing that no publisher has approved
    PUBLISHED = "published"
    REJECTED = "rejected"


class SubmittedJob(BaseModel):

    state: JobState
    # The listing's key on the careers page, while there is one
    key: str | None


class JobDraft(BaseModel):

    key: str
    # Labels of fields to look at: their text did not fit, and was shortened or left out
    check: list[str]


class EnquiryItem(BaseModel):

    id: int
    source: EnquirySource
    status: EnquiryStatus
    name: str
    email: str
    mobile: str
    profile: str
    company: str
    message: str
    # In the media library
    logo_id: int | None
    # Post a Job only
    job: SubmittedJob | None
    note: str
    created_at: UtcDatetime
    handled_at: UtcDatetime | None
    handled_by: str | None
    # The email to staff: pending, sending, sent, failed or off. None: spam, or from before.
    notify_status: str | None
    notify_error: str
    notify_attempted_at: UtcDatetime | None


class EnquiryPage(BaseModel):

    items: list[EnquiryItem]
    total: int
    page: int
    page_size: int
    # Waiting for a first answer, whatever the filters are
    new: int


class EnquiryUpdate(BaseModel):

    model_config = ConfigDict(extra="forbid")

    # Only what is sent changes.
    status: EnquiryStatus = EnquiryStatus.NEW
    note: Annotated[str, Field(max_length=2000)] = ""

    @field_validator("note")
    @classmethod
    def tidy(cls, value: str) -> str:
        value = value.replace("\r\n", "\n").replace("\r", "\n")
        return "\n".join(_CONTROL.sub(" ", line).rstrip() for line in value.split("\n")).strip()


# --- PGDA leads and campaign reports ----------------------------------------------------------

class Campaign(BaseModel):
    """The UTM parameters an enquiry arrived with. All empty: Direct / Unattributed."""

    source: str
    medium: str
    campaign: str
    content: str
    term: str


class LeadNote(BaseModel):

    id: int
    body: str
    author: str | None
    created_at: UtcDatetime


class StaffMember(BaseModel):

    id: int
    full_name: str


class LeadItem(BaseModel):

    id: int
    status: EnquiryStatus
    lead_status: LeadStatus
    name: str
    email: str
    mobile: str
    profile: str
    campaign: Campaign
    assigned_to: StaffMember | None
    follow_up_on: date | None
    notes: int
    created_at: UtcDatetime
    handled_at: UtcDatetime | None
    handled_by: str | None
    notify_status: str | None


class LeadDetail(LeadItem):

    # The single team note kept with every enquiry, from the Enquiries screen
    note: str
    history: list[LeadNote]


class LeadPage(BaseModel):

    items: list[LeadItem]
    total: int
    page: int
    page_size: int


class LeadUpdate(BaseModel):

    model_config = ConfigDict(extra="forbid")

    # Only what is sent changes. `assigned_to` and `follow_up_on` may be null to clear them.
    lead_status: LeadStatus = LeadStatus.NEW
    assigned_to: int | None = None
    follow_up_on: date | None = None


class NewLeadNote(BaseModel):

    model_config = ConfigDict(extra="forbid")

    body: Annotated[str, Field(min_length=1, max_length=2000)]

    @field_validator("body")
    @classmethod
    def some_words(cls, value: str) -> str:
        value = value.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not value:
            raise PydanticCustomError("body", "Write the note first")
        return value


class FilterChoices(BaseModel):
    """Values to filter by, from the leads themselves. Empty means Direct / Unattributed."""

    sources: list[str]
    campaigns: list[str]


class Count(BaseModel):

    key: str
    label: str
    leads: int
    enrolled: int


class TrendPoint(BaseModel):

    start: date
    leads: int
    enrolled: int


class CampaignReport(BaseModel):
    """PGDA leads in the chosen period (dates in India time, both ends included). Spam is left out."""

    date_from: date | None
    date_to: date | None
    total: int
    enrolled: int
    # Enrolled leads as a share of all leads, 0 to 1
    # None: no leads in the period, so nothing to divide by
    conversion: float | None
    by_status: list[Count]
    by_source: list[Count]
    by_campaign: list[Count]
    daily: list[TrendPoint]
    weekly: list[TrendPoint]
    monthly: list[TrendPoint]

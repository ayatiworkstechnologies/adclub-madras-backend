import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from pydantic_core import PydanticCustomError

from app.common.schemas import UtcDatetime
from app.modules.enquiries.model import EnquirySource, EnquiryStatus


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


class EnquiryReceived(BaseModel):

    received: bool = True


class EnquiryItem(BaseModel):

    id: int
    source: EnquirySource
    status: EnquiryStatus
    name: str
    email: str
    mobile: str
    profile: str
    note: str
    created_at: UtcDatetime
    handled_at: UtcDatetime | None
    handled_by: str | None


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

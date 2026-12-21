from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.common.schemas import UtcDatetime


FullName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150, pattern=r"^[^\x00-\x1f\x7f<>]*$")
]


class _Account(BaseModel):

    model_config = ConfigDict(extra="forbid")

    @field_validator("email", check_fields=False)
    @classmethod
    def lower_case(cls, value: str) -> str:
        return value.lower()


class UserCreate(_Account):

    full_name: FullName
    email: EmailStr = Field(max_length=255)
    role: str = Field(max_length=100)


class UserUpdate(_Account):
    """Only what is sent changes."""

    full_name: FullName = ""
    email: EmailStr = Field(default="", max_length=255)
    role: str = Field(default="", max_length=100)
    is_active: bool = True


class UserItem(BaseModel):

    id: int
    full_name: str
    email: str
    # Codes of the roles that give access to the CMS: one, unless set up by hand
    roles: list[str]
    is_active: bool
    active_sessions: int
    last_login_at: UtcDatetime | None
    created_at: UtcDatetime


class UserPage(BaseModel):

    items: list[UserItem]
    total: int
    page: int
    page_size: int


class PasswordLinkResponse(BaseModel):
    """Shown once: only a digest of the token is kept."""

    token: str
    expires_at: UtcDatetime


class UserCreated(BaseModel):

    user: UserItem
    password_link: PasswordLinkResponse


class SetPassword(BaseModel):

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=128)
    password: str = Field(max_length=1000)


class ChangePassword(BaseModel):

    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=128)
    password: str = Field(max_length=1000)

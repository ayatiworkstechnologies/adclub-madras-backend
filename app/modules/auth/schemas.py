from pydantic import BaseModel, EmailStr, Field, field_validator


class LoginRequest(BaseModel):

    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalise_email(cls, value: str) -> str:
        return value.strip().lower()


class CurrentUserResponse(BaseModel):

    id: int
    full_name: str
    email: str
    roles: list[str]
    permissions: list[str]

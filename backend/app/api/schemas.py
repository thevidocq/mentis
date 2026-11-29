"""Request and response models for the API."""

import uuid
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, EmailStr, Field, StringConstraints

from app.core.names import clean_name

# A person's name: invisible characters dropped, spaces collapsed, never empty.
Name = Annotated[str, BeforeValidator(clean_name), StringConstraints(min_length=1, max_length=120)]


def name_type(min_length: int, max_length: int):
    """A cleaned name (customers, providers, integrations, chat titles) with these limits on what is left."""
    return Annotated[str, BeforeValidator(clean_name), StringConstraints(min_length=min_length, max_length=max_length)]


class TenantRef(BaseModel):
    id: uuid.UUID
    name: str
    is_general: bool = False


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    tenants: list[TenantRef] = []  # tenant admins and analysts: the customers they see
    all_tenants: bool = False      # every customer, including future ones
    can_manage_general: bool = False  # tenant admins who manage the General Knowledge Base
    totp_enabled: bool
    mfa_required: bool = True  # False: signs in with the password only (set by an admin)
    preferences: dict = {}


THEMES = ("light", "medium", "dark")


class ProfileUpdate(BaseModel):
    full_name: Name | None = None
    theme: str | None = None


class SetupStatus(BaseModel):
    needs_setup: bool
    web_setup: bool = False


class SetupRequest(BaseModel):
    email: EmailStr
    full_name: Name
    password: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=1024)


class LoginResponse(BaseModel):
    # "mfa_required": enter the TOTP code; "mfa_enrollment": set up the authenticator first;
    # "done": signed in with the password only (the session cookie is set, `user` is filled).
    next_step: str
    challenge: str = ""
    user: UserOut | None = None


class EnrollRequest(BaseModel):
    challenge: str


class EnrollResponse(BaseModel):
    secret: str
    otpauth_uri: str


class VerifyRequest(BaseModel):
    challenge: str
    code: str = Field(min_length=6, max_length=8)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(max_length=1024)
    new_password: str

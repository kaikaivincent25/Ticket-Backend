from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


class ProfileUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=160)
    display_name: str | None = Field(default=None, min_length=1, max_length=160)
    first_name: str | None = Field(default=None, max_length=80)
    last_name: str | None = Field(default=None, max_length=80)
    preferred_name: str | None = Field(default=None, max_length=80)
    phone: str | None = Field(default=None, max_length=40)
    location: str | None = Field(default=None, max_length=160)
    bio: str | None = Field(default=None, max_length=1000)
    date_of_birth: date | None = None
    nationality: str | None = Field(default=None, max_length=80)
    preferred_language: str | None = Field(default=None, min_length=2, max_length=12)
    accessibility_needs: str | None = Field(default=None, max_length=1000)
    notification_preferences: dict[str, bool] | None = None
    extra: dict[str, object] | None = None
    national_id: str | None = Field(default=None, min_length=3, max_length=80)


class OrganizationCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    legal_name: str | None = Field(default=None, min_length=2, max_length=200)
    organization_type: str | None = Field(default=None, min_length=2, max_length=60)
    country: str | None = Field(default=None, max_length=80)
    public_email: str | None = Field(default=None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    public_phone: str | None = Field(default=None, max_length=40)
    website_url: HttpUrl | None = None
    description: str | None = Field(default=None, max_length=2000)


class OrganizationUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=160)
    legal_name: str | None = Field(default=None, min_length=2, max_length=200)
    organization_type: str | None = Field(default=None, min_length=2, max_length=60)
    registration_number: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=80)
    public_email: str | None = Field(default=None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    public_phone: str | None = Field(default=None, max_length=40)
    website_url: HttpUrl | None = None
    description: str | None = Field(default=None, max_length=2000)
    privacy_policy_url: HttpUrl | None = None
    terms_url: HttpUrl | None = None


class OrganizationAddressInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address_type: Literal["headquarters", "branch", "mailing", "venue"] = "headquarters"
    country: str = Field(min_length=2, max_length=80)
    region: str | None = Field(default=None, max_length=100)
    city: str = Field(min_length=1, max_length=100)
    street_address: str = Field(min_length=2, max_length=240)
    postal_code: str | None = Field(default=None, max_length=30)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    is_primary: bool = False


class OrganizationContactInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contact_type: Literal["public", "operations", "privacy", "billing"] = "public"
    full_name: str = Field(min_length=2, max_length=160)
    job_title: str | None = Field(default=None, max_length=120)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str | None = Field(default=None, max_length=40)
    is_primary: bool = False


class OrganizationDocumentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_type: Literal["registration", "tax", "license", "accreditation", "authority", "other"]
    storage_path: str = Field(min_length=3, max_length=500)
    original_name: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(min_length=1, max_length=120)
    size_bytes: int = Field(gt=0, le=10 * 1024 * 1024)
    expires_at: date | None = None


class OrganizationInvitationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str | None = Field(default=None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str | None = Field(default=None, pattern=r"^\+[1-9]\d{1,14}$")
    role: Literal["admin", "staff"] = "staff"

    @model_validator(mode="after")
    def require_contact(self):
        if bool(self.email) == bool(self.phone):
            raise ValueError("Provide exactly one email address or phone number")
        return self


class MembershipUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["admin", "staff"]


class DeletionRequestInput(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class OrganizationResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    owner_id: UUID
    verification_status: str
    profile_status: str

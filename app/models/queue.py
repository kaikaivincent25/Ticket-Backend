from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EventCreate(BaseModel):
    slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title: str = Field(min_length=1, max_length=200)
    mode: Literal["queue", "attendance", "ticketed"] = "queue"
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    status: Literal["draft", "published", "paused", "ended", "archived"] = "draft"
    location_lat: float | None = Field(default=None, ge=-90, le=90)
    location_lng: float | None = Field(default=None, ge=-180, le=180)
    geofence_radius_m: int | None = Field(default=None, ge=1, le=100000)
    requires_geofence: bool = False
    retention_default_hours: int = Field(default=24, ge=1, le=8760)
    event_type: str = Field(default="general", min_length=2, max_length=40)
    description: str | None = Field(default=None, max_length=2000)
    venue: str | None = Field(default=None, max_length=240)


class EventUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    status: Literal["draft", "published", "paused", "ended", "archived"] | None = None
    requires_geofence: bool | None = None
    retention_default_hours: int | None = Field(default=None, ge=1, le=8760)
    event_type: str | None = Field(default=None, min_length=2, max_length=40)
    description: str | None = Field(default=None, max_length=2000)
    venue: str | None = Field(default=None, max_length=240)
    program_url: str | None = Field(default=None, max_length=1000)
    program_name: str | None = Field(default=None, max_length=255)


class EventFieldInput(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    label: str = Field(min_length=1, max_length=120)
    type: Literal["text", "phone", "email", "number", "date", "boolean", "select"]
    required: bool = False
    sensitive: bool = False
    sort_order: int = Field(ge=0)


class ServiceInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    prefix: str = Field(pattern=r"^[A-Z0-9]{1,8}$")
    capacity: int | None = Field(default=None, gt=0)


class ConsentQueueRequest(BaseModel):
    service_id: UUID
    fields_shared: list[str] = Field(default_factory=list, max_length=100)
    submitted_data: dict[str, Any] = Field(default_factory=dict, max_length=100)
    consent_version: str = Field(default="v1", min_length=1, max_length=40)
    purpose: str = Field(default="event_registration", min_length=2, max_length=80)


class CheckInRequest(BaseModel):
    fields_shared: list[str] = Field(default_factory=list, max_length=100)
    submitted_data: dict[str, Any] = Field(default_factory=dict, max_length=100)


class TicketedEntryRequest(BaseModel):
    fields_shared: list[str] = Field(default_factory=list, max_length=100)
    submitted_data: dict[str, Any] = Field(default_factory=dict, max_length=100)
    consent_version: str = Field(default="v1", min_length=1, max_length=40)
    purpose: str = Field(default="event_entry", min_length=2, max_length=80)


class TicketAction(BaseModel):
    status: Literal["called", "served", "no_show", "cancelled"]


class TicketResponse(BaseModel):
    id: UUID
    event_id: UUID
    service_id: UUID
    number: int
    status: str
    joined_at: datetime
    called_at: datetime | None = None
    served_at: datetime | None = None
    position: int | None = None

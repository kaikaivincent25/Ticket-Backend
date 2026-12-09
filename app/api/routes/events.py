import hashlib
import secrets
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from ...core.database import database_client, public_database_client
from ...core.encryption import encrypt_sensitive_fields
from ...core.rate_limit import rate_limit
from ...models.queue import CheckInRequest, EventCreate, EventFieldInput, EventUpdate, ServiceInput, TicketedEntryRequest
from ...security import require_org_role, require_user
from ...services.queue import get_event

router = APIRouter(prefix="/api/v1", tags=["events"])
User = Annotated[dict, Depends(require_user)]


@router.get("/events")
async def list_events(user: User) -> list[dict]:
    result = database_client(user["access_token"]).table("events").select("id,org_id,slug,title,mode,event_type,description,venue,program_url,program_name,starts_at,ends_at,status,location_lat,location_lng,geofence_radius_m,requires_geofence,retention_default_hours,created_at,updated_at").in_("status", ["published", "paused"]).order("starts_at").execute()
    return result.data or []


@router.get("/public/events/{slug}")
async def get_public_event(slug: str) -> dict:
    """Return only the fields needed to render an unauthenticated event landing page."""
    client = public_database_client()
    event_result = client.rpc("public_event_by_slug", {"p_slug": slug}).execute()
    event = (event_result.data or [None])[0]
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    fields = client.table("event_fields").select("id,event_id,key,label,type,required,sensitive,sort_order").eq("event_id", event["id"]).order("sort_order").execute()
    services = client.table("services").select("id,event_id,name,prefix,capacity").eq("event_id", event["id"]).order("name").execute()
    return {"event": event, "fields": fields.data or [], "services": services.data or []}


@router.get("/events/{event_id}")
async def get_event_details(event_id: UUID, user: User) -> dict:
    client = database_client(user["access_token"])
    event = get_event(client, event_id)
    if event["status"] not in ("published", "paused"):
        raise HTTPException(status_code=404, detail="Event not found")
    services = client.table("services").select("id,event_id,name,prefix,capacity").eq("event_id", str(event_id)).order("name").execute()
    fields = client.table("event_fields").select("id,event_id,key,label,type,required,sensitive,sort_order").eq("event_id", str(event_id)).order("sort_order").execute()
    return {"event": {key: event.get(key) for key in ("id", "org_id", "slug", "title", "mode", "event_type", "description", "venue", "program_url", "program_name", "starts_at", "ends_at", "status", "location_lat", "location_lng", "requires_geofence")}, "services": services.data or [], "fields": fields.data or []}


@router.post("/events/{event_id}/check-in", status_code=status.HTTP_201_CREATED)
async def check_in_to_event(event_id: UUID, payload: CheckInRequest, user: User) -> dict:
    client = database_client(user["access_token"])
    event = get_event(client, event_id)
    if event["status"] not in ("published", "paused"):
        raise HTTPException(status_code=404, detail="Event not found")
    if event["mode"] != "attendance":
        raise HTTPException(status_code=409, detail="This event uses a queue registration")
    fields = client.table("event_fields").select("key,required,sensitive").eq("event_id", str(event_id)).execute().data or []
    submitted = payload.submitted_data
    allowed = {field["key"] for field in fields}
    unknown = set(submitted) - allowed
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown event fields: {', '.join(sorted(unknown))}")
    missing = [field["key"] for field in fields if field["required"] and field["key"] not in submitted]
    if missing:
        raise HTTPException(status_code=422, detail=f"Required fields missing: {', '.join(missing)}")
    if set(payload.fields_shared) != set(submitted):
        raise HTTPException(status_code=422, detail="Every submitted field must be explicitly shared")
    client.table("consents").upsert({"user_id": user["id"], "event_id": str(event_id), "fields_shared": payload.fields_shared, "consent_version": "v1", "purpose": "event_attendance"}, on_conflict="user_id,event_id").execute()
    client.table("consent_events").insert({"user_id": user["id"], "event_id": str(event_id), "action": "granted", "fields_shared": payload.fields_shared, "consent_version": "v1", "purpose": "event_attendance"}).execute()
    sensitive = {field["key"] for field in fields if field["sensitive"]}
    submitted = encrypt_sensitive_fields(submitted, sensitive)
    latest = client.table("check_ins").select("id,event_id,type,at,submitted_data").eq("event_id", str(event_id)).eq("user_id", user["id"]).order("at", desc=True).limit(1).execute().data or []
    next_type = "out" if latest and latest[0]["type"] == "in" else "in"
    result = client.table("check_ins").insert({"event_id": str(event_id), "user_id": user["id"], "type": next_type, "submitted_data": submitted}).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Check-in could not be recorded")
    return result.data[0] | {"state": next_type, "message": "You are checked in." if next_type == "in" else "You are checked out."}


@router.post("/events/{event_id}/entry", status_code=status.HTTP_201_CREATED)
async def issue_entry_ticket(event_id: UUID, payload: TicketedEntryRequest, user: User) -> dict:
    client = database_client(user["access_token"])
    event = get_event(client, event_id)
    if event["status"] not in ("published", "paused") or event["mode"] != "ticketed":
        raise HTTPException(status_code=409, detail="This ticketed event is not available")
    fields = client.table("event_fields").select("key,required,sensitive").eq("event_id", str(event_id)).execute().data or []
    allowed = {field["key"] for field in fields}
    unknown = set(payload.submitted_data) - allowed
    missing = [field["key"] for field in fields if field["required"] and field["key"] not in payload.submitted_data]
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown event fields: {', '.join(sorted(unknown))}")
    if missing:
        raise HTTPException(status_code=422, detail=f"Required fields missing: {', '.join(missing)}")
    if set(payload.fields_shared) != set(payload.submitted_data):
        raise HTTPException(status_code=422, detail="Every submitted field must be explicitly shared")
    existing = client.table("entry_tickets").select("*").eq("event_id", str(event_id)).eq("user_id", user["id"]).in_("status", ["issued", "checked_in"]).maybe_single().execute()
    if existing.data:
        return existing.data
    sensitive = {field["key"] for field in fields if field["sensitive"]}
    submitted = encrypt_sensitive_fields(payload.submitted_data, sensitive)
    client.table("consents").upsert({"user_id": user["id"], "event_id": str(event_id), "fields_shared": payload.fields_shared, "consent_version": payload.consent_version, "purpose": payload.purpose}, on_conflict="user_id,event_id").execute()
    result = client.table("entry_tickets").insert({"event_id": str(event_id), "user_id": user["id"], "ticket_code": "FP-" + secrets.token_urlsafe(6).upper(), "submitted_data": submitted}).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Entry ticket could not be issued")
    return result.data[0]


@router.post("/organizations/{org_id}/events", status_code=status.HTTP_201_CREATED)
async def create_event(org_id: UUID, payload: EventCreate, user: User) -> dict:
    profile = database_client(user["access_token"]).table("profiles").select("account_type").eq("id", user["id"]).maybe_single().execute()
    if not profile.data or profile.data.get("account_type") != "organizer":
        raise HTTPException(status_code=403, detail="Organizer account required to create events")
    require_org_role(user, str(org_id), ("owner", "admin"))
    client = database_client(user["access_token"])
    result = client.table("events").insert({"org_id": str(org_id), **payload.model_dump()}).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Event could not be created")
    if payload.mode == "queue":
        client.table("services").insert({"event_id": result.data[0]["id"], "name": "General queue", "prefix": "GEN"}).execute()
    token = secrets.token_urlsafe(24)
    client.table("event_qr_tokens").insert({"event_id": result.data[0]["id"], "token_hash": hashlib.sha256(token.encode()).hexdigest()}).execute()
    return result.data[0] | {"qr_token": token}


@router.patch("/events/{event_id}")
async def update_event(event_id: UUID, payload: EventUpdate, user: User) -> dict:
    client = database_client(user["access_token"])
    event = get_event(client, event_id)
    require_org_role(user, event["org_id"], ("owner", "admin"))
    result = client.table("events").update(payload.model_dump(exclude_unset=True)).eq("id", str(event_id)).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Event not found")
    return result.data[0]


@router.put("/events/{event_id}/fields")
async def configure_fields(event_id: UUID, fields: list[EventFieldInput], user: User) -> list[dict]:
    client = database_client(user["access_token"])
    event = get_event(client, event_id)
    require_org_role(user, event["org_id"], ("owner", "admin"))
    client.table("event_fields").delete().eq("event_id", str(event_id)).execute()
    if not fields:
        return []
    result = client.table("event_fields").insert([{**field.model_dump(), "event_id": str(event_id)} for field in fields]).execute()
    return result.data or []


@router.put("/events/{event_id}/services")
async def configure_services(event_id: UUID, services: list[ServiceInput], user: User) -> list[dict]:
    client = database_client(user["access_token"])
    event = get_event(client, event_id)
    require_org_role(user, event["org_id"], ("owner", "admin"))
    result = client.table("services").upsert([{**service.model_dump(), "event_id": str(event_id)} for service in services], on_conflict="event_id,name").execute()
    return result.data or []


@router.get("/qr/{token}/event", dependencies=[rate_limit("qr")])
async def resolve_qr_token(token: str, request: Request, user: User) -> dict:
    client = database_client(user["access_token"])
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    result = client.table("event_qr_tokens").select("event_id,expires_at,revoked_at").eq("token_hash", token_hash).maybe_single().execute()
    if not result.data or result.data["revoked_at"] is not None:
        raise HTTPException(status_code=404, detail="QR token is invalid")
    expires_at = result.data.get("expires_at")
    if expires_at and datetime.fromisoformat(expires_at.replace("Z", "+00:00")) <= datetime.now(UTC):
        raise HTTPException(status_code=410, detail="QR token has expired")
    event = get_event(client, UUID(result.data["event_id"]))
    if event["status"] not in ("published", "paused"):
        raise HTTPException(status_code=410, detail="Event is not active")
    return {"event": {key: event[key] for key in ("id", "slug", "title", "mode", "starts_at", "ends_at", "status")}}

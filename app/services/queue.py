from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from supabase import Client

from ..core.encryption import encrypt_sensitive_fields


def _one(result: Any, detail: str) -> dict:
    data = result.data
    if isinstance(data, list):
        data = data[0] if data else None
    if not data:
        raise HTTPException(status_code=404, detail=detail)
    return data


def get_event(client: Client, event_id: UUID) -> dict:
    return _one(client.table("events").select("*").eq("id", str(event_id)).maybe_single().execute(), "Event not found")


def get_event_fields(client: Client, event_id: UUID) -> list[dict]:
    return client.table("event_fields").select("id,event_id,key,label,type,required,sensitive,sort_order").eq("event_id", str(event_id)).order("sort_order").execute().data or []


def create_ticket(client: Client, user_id: str, event_id: UUID, service_id: UUID, fields_shared: list[str], submitted_data: dict[str, Any], consent_version: str = "v1", purpose: str = "event_registration") -> dict:
    fields = get_event_fields(client, event_id)
    by_key = {field["key"]: field for field in fields}
    unknown = set(submitted_data) - set(by_key)
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown event fields: {', '.join(sorted(unknown))}")
    missing = [field["key"] for field in fields if field["required"] and field["key"] not in submitted_data]
    if missing:
        raise HTTPException(status_code=422, detail=f"Required fields missing: {', '.join(missing)}")
    if any(key not in by_key for key in fields_shared):
        raise HTTPException(status_code=422, detail="Consent contains an unknown field")
    if set(fields_shared) != set(submitted_data):
        raise HTTPException(status_code=422, detail="Every submitted field must be explicitly shared")
    sensitive = {key for key, field in by_key.items() if field["sensitive"]}
    encrypted = encrypt_sensitive_fields(submitted_data, sensitive)
    consent = {
        "user_id": user_id,
        "event_id": str(event_id),
        "fields_shared": fields_shared,
        "consent_version": consent_version,
        "purpose": purpose,
    }
    client.table("consents").upsert(consent, on_conflict="user_id,event_id").execute()
    client.table("consent_events").insert({
        "user_id": user_id,
        "event_id": str(event_id),
        "action": "granted",
        "fields_shared": fields_shared,
        "consent_version": consent_version,
        "purpose": purpose,
    }).execute()
    try:
        result = client.rpc("issue_queue_ticket", {"p_event_id": str(event_id), "p_service_id": str(service_id), "p_user_id": user_id, "p_submitted_data": encrypted}).execute()
    except Exception as error:
        raise HTTPException(status_code=409, detail="Unable to issue queue ticket") from error
    return _one(result, "Ticket could not be issued")


def public_ticket(ticket: dict, position: int | None = None) -> dict:
    return {key: ticket.get(key) for key in ("id", "event_id", "service_id", "number", "status", "joined_at", "called_at", "served_at")} | {"position": position}


def ticket_position(client: Client, ticket: dict) -> int | None:
    if ticket.get("status") != "waiting":
        return None
    result = client.table("tickets").select("id", count="exact").eq("service_id", ticket["service_id"]).eq("status", "waiting").lt("number", ticket["number"]).execute()
    return (result.count or 0) + 1


def get_ticket(client: Client, ticket_id: UUID, user_id: str) -> dict:
    return _one(client.table("tickets").select("id,event_id,service_id,number,status,joined_at,called_at,served_at,user_id").eq("id", str(ticket_id)).eq("user_id", user_id).maybe_single().execute(), "Ticket not found")


def update_ticket(client: Client, ticket_id: UUID, status: str) -> dict:
    if status not in {"called", "served", "no_show", "cancelled"}:
        raise HTTPException(status_code=422, detail="Unsupported ticket transition")
    changes: dict[str, Any] = {"status": status}
    if status == "called":
        changes["called_at"] = datetime.now(UTC).isoformat()
    if status == "served":
        changes["served_at"] = datetime.now(UTC).isoformat()
    return _one(client.table("tickets").update(changes).eq("id", str(ticket_id)).eq("status", "waiting" if status == "called" else "called").execute(), "Ticket is not in a transitionable state")

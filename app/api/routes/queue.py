from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from ...core.database import database_client
from ...core.rate_limit import enforce_rate_limit
from ...models.queue import ConsentQueueRequest, TicketAction
from ...security import require_org_role, require_user
from ...services.queue import get_event, get_ticket, public_ticket, ticket_position, update_ticket, create_ticket

router = APIRouter(prefix="/api/v1", tags=["queue"])
User = Annotated[dict, Depends(require_user)]


def queue_rate_limit(request: Request) -> None:
    enforce_rate_limit(request, "queue")


@router.get("/tickets")
async def list_my_tickets(user: User) -> list[dict]:
    result = database_client(user["access_token"]).table("tickets").select("id,event_id,service_id,number,status,joined_at,called_at,served_at,events(title,starts_at,ends_at,location_lat,location_lng),services(name,prefix)").eq("user_id", user["id"]).order("joined_at", desc=True).execute()
    return result.data or []


@router.get("/organizations/{org_id}/operations")
async def organization_operations(org_id: UUID, user: User) -> dict:
    client = database_client(user["access_token"])
    require_org_role(user, str(org_id), ("owner", "admin", "staff"))
    events = client.table("events").select("id,slug,title,mode,status").eq("org_id", str(org_id)).in_("status", ["published", "paused"]).order("created_at", desc=True).execute().data or []
    payload = []
    for event in events:
        services = client.table("services").select("id,name,prefix,capacity").eq("event_id", event["id"]).order("name").execute().data or []
        tickets = client.table("tickets").select("id,event_id,service_id,number,status,joined_at,called_at,served_at,services(name,prefix)").eq("event_id", event["id"]).in_("status", ["waiting", "called"]).order("number").execute().data or []
        check_ins = client.table("check_ins").select("id,event_id,user_id,type,at").eq("event_id", event["id"]).order("at", desc=True).limit(100).execute().data or []
        payload.append({"event": event, "services": services, "tickets": tickets, "check_ins": check_ins})
    return {"organization_id": str(org_id), "events": payload}


@router.post("/events/{event_id}/consent-queue", status_code=status.HTTP_201_CREATED, dependencies=[Depends(queue_rate_limit)])
async def consent_and_join(event_id: UUID, payload: ConsentQueueRequest, user: User) -> dict:
    client = database_client(user["access_token"])
    ticket = create_ticket(client, user["id"], event_id, payload.service_id, payload.fields_shared, payload.submitted_data, payload.consent_version, payload.purpose)
    return public_ticket(ticket, ticket_position(client, ticket))


@router.get("/tickets/{ticket_id}")
async def get_my_ticket(ticket_id: UUID, user: User) -> dict:
    client = database_client(user["access_token"])
    ticket = get_ticket(client, ticket_id, user["id"])
    return public_ticket(ticket, ticket_position(client, ticket))


@router.delete("/tickets/{ticket_id}")
async def cancel_ticket(ticket_id: UUID, user: User) -> dict:
    client = database_client(user["access_token"])
    ticket = get_ticket(client, ticket_id, user["id"])
    if ticket["status"] != "waiting":
        raise HTTPException(status_code=409, detail="Only waiting tickets can be cancelled")
    result = client.table("tickets").update({"status": "cancelled"}).eq("id", str(ticket_id)).eq("user_id", user["id"]).eq("status", "waiting").execute()
    if not result.data:
        raise HTTPException(status_code=409, detail="Ticket was already updated")
    return public_ticket(result.data[0])


@router.post("/events/{event_id}/queue/next")
async def call_next(event_id: UUID, service_id: UUID, user: User) -> dict:
    client = database_client(user["access_token"])
    event = get_event(client, event_id)
    require_org_role(user, event["org_id"], ("owner", "admin", "staff"))
    result = client.table("tickets").select("id,event_id,service_id,number,status,joined_at,called_at,served_at").eq("event_id", str(event_id)).eq("service_id", str(service_id)).eq("status", "waiting").order("number").limit(1).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Queue is empty")
    ticket = update_ticket(client, UUID(result.data[0]["id"]), "called")
    return public_ticket(ticket)


@router.post("/tickets/{ticket_id}/action")
async def staff_ticket_action(ticket_id: UUID, payload: TicketAction, user: User) -> dict:
    client = database_client(user["access_token"])
    ticket = client.table("tickets").select("id,event_id,service_id,number,status,joined_at,called_at,served_at").eq("id", str(ticket_id)).maybe_single().execute().data
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    event = get_event(client, UUID(ticket["event_id"]))
    require_org_role(user, event["org_id"], ("owner", "admin", "staff"))
    return public_ticket(update_ticket(client, ticket_id, payload.status))

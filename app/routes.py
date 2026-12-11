"""Compatibility entry point for the v1 API router."""
import base64
import hashlib
import secrets
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from postgrest.exceptions import APIError

from .api.routes import events_router, queue_router
from .models.accounts import (
    OrganizationAddressInput,
    OrganizationContactInput,
    OrganizationCreateInput,
    OrganizationDocumentInput,
    OrganizationInvitationInput,
    OrganizationUpdateInput,
    MembershipUpdateInput,
    DeletionRequestInput,
    ProfileUpdateInput,
)
from .core.database import database_client
from .core.encryption import encrypt_value
from .security import require_org_role, require_user

router = APIRouter()
router.include_router(events_router)
router.include_router(queue_router)


ProfileUpdate = ProfileUpdateInput
OrganizationCreate = OrganizationCreateInput


class OwnershipTransferInput(BaseModel):
    new_owner_user_id: UUID


class DocumentCreate(BaseModel):
    storage_path: str = Field(min_length=3, max_length=500)
    original_name: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(min_length=1, max_length=120)
    size_bytes: int = Field(gt=0, le=10 * 1024 * 1024)
    visibility: str = Field(default="private", pattern=r"^(private|approved_organizations)$")


class DocumentUpdate(BaseModel):
    visibility: str = Field(pattern=r"^(private|approved_organizations)$")


User = Annotated[dict, Depends(require_user)]


def require_org_admin(organization_id: str, user: dict) -> dict:
    return require_org_role(user, organization_id, ("owner", "admin"))


def _public_profile(data: dict | None, user_id: str) -> dict:
    profile = data or {"id": user_id, "full_name": "", "phone": "", "location": "", "extra": {}, "account_type": "visitor"}
    return {
        "id": profile.get("id", user_id),
        "full_name": profile.get("full_name", ""),
        "display_name": profile.get("full_name", ""),
        "phone": profile.get("phone"),
        "location": profile.get("location", ""),
        "first_name": profile.get("first_name"),
        "last_name": profile.get("last_name"),
        "preferred_name": profile.get("preferred_name"),
        "bio": profile.get("bio"),
        "date_of_birth": profile.get("date_of_birth"),
        "nationality": profile.get("nationality"),
        "preferred_language": profile.get("preferred_language", "en"),
        "accessibility_needs": profile.get("accessibility_needs"),
        "notification_preferences": profile.get("notification_preferences", {}),
        "account_type": profile.get("account_type", "visitor"),
        "extra": profile.get("extra", {}),
        "created_at": profile.get("created_at"),
        "updated_at": profile.get("updated_at"),
    }


@router.get("/api/v1/profile")
async def get_profile(user: User) -> dict:
    result = database_client(user["access_token"]).table("profiles").select("*").eq("id", user["id"]).maybe_single().execute()
    return _public_profile(result.data, user["id"])


@router.patch("/api/v1/profile")
async def update_profile(payload: ProfileUpdate, user: User) -> dict:
    changes = payload.model_dump(exclude_unset=True, mode="json")
    display_name = changes.pop("display_name", None)
    if display_name is not None and "full_name" not in changes:
        changes["full_name"] = display_name
    national_id = changes.pop("national_id", None)
    if national_id is not None:
        try:
            encrypted = encrypt_value(national_id)
        except RuntimeError as error:
            raise HTTPException(status_code=503, detail="National ID storage is not configured. Set SENSITIVE_DATA_ENCRYPTION_KEY in backend/.env.") from error
        changes["national_id_encrypted"] = "\\x" + base64.urlsafe_b64decode(encrypted.encode()).hex()
    changes["id"] = user["id"]
    result = database_client(user["access_token"]).table("profiles").upsert(changes, on_conflict="id").execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Profile not found")
    return _public_profile(result.data[0], user["id"])


@router.get("/api/v1/organizations")
async def list_organizations(user: User) -> list[dict]:
    result = database_client(user["access_token"]).table("org_members").select("org_id,role,organizations(id,name,slug,owner_id,profile_status,verification_status,created_at,updated_at)").eq("user_id", user["id"]).execute()
    return [
        {
            "organization_id": membership["org_id"],
            "role": membership["role"],
            "organizations": membership.get("organizations"),
        }
        for membership in result.data or []
    ]


@router.post("/api/v1/organizations", status_code=201)
async def create_organization(payload: OrganizationCreate, user: User) -> dict:
    data = payload.model_dump(mode="json")
    data["owner_id"] = user["id"]
    try:
        result = database_client(user["access_token"]).table("organizations").insert(data).execute()
    except APIError as error:
        if error.code == "23505":
            raise HTTPException(status_code=409, detail="An organization with this slug already exists") from error
        if error.code == "42501":
            raise HTTPException(status_code=403, detail="You do not have permission to create this organization") from error
        if error.code in {"42703", "42P01"}:
            raise HTTPException(status_code=503, detail="Organization storage is out of date. Apply the latest Supabase migrations, then try again.") from error
        raise HTTPException(status_code=400, detail="The organization could not be created. Check the organization details and try again.") from error
    if not result.data:
        raise HTTPException(status_code=400, detail="Organization could not be created")
    return result.data[0]


@router.get("/api/v1/organizations/{organization_id}")
async def get_organization(organization_id: str, user: User) -> dict:
    client = database_client(user["access_token"])
    membership = client.table("org_members").select("role").eq("org_id", organization_id).eq("user_id", user["id"]).maybe_single().execute()
    if not membership.data:
        raise HTTPException(status_code=404, detail="Organization not found")
    organization = client.table("organizations").select("*").eq("id", organization_id).maybe_single().execute()
    if not organization.data:
        raise HTTPException(status_code=404, detail="Organization not found")
    return organization.data


@router.patch("/api/v1/organizations/{organization_id}")
async def update_organization(organization_id: str, payload: OrganizationUpdateInput, user: User) -> dict:
    client = database_client(user["access_token"])
    membership = client.table("org_members").select("role").eq("org_id", organization_id).eq("user_id", user["id"]).maybe_single().execute()
    if not membership.data or membership.data["role"] not in ("owner", "admin"):
        raise HTTPException(status_code=403, detail="Organization permission required")
    result = client.table("organizations").update(payload.model_dump(exclude_unset=True, mode="json")).eq("id", organization_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Organization not found")
    return result.data[0]


@router.post("/api/v1/organizations/{organization_id}/submit-verification")
async def submit_organization_verification(organization_id: str, user: User) -> dict:
    client = database_client(user["access_token"])
    membership = client.table("org_members").select("role").eq("org_id", organization_id).eq("user_id", user["id"]).maybe_single().execute()
    if not membership.data or membership.data["role"] not in ("owner", "admin"):
        raise HTTPException(status_code=403, detail="Organization permission required")
    organization = client.table("organizations").select("legal_name,organization_type,country,public_email,description").eq("id", organization_id).maybe_single().execute()
    if not organization.data:
        raise HTTPException(status_code=404, detail="Organization not found")
    required = ("legal_name", "organization_type", "country", "public_email", "description")
    if any(not organization.data.get(field) for field in required):
        raise HTTPException(status_code=422, detail="Complete the organization profile before submitting verification")
    result = client.table("organizations").update({"profile_status": "complete", "verification_status": "submitted"}).eq("id", organization_id).execute()
    return result.data[0]


@router.post("/api/v1/organizations/{organization_id}/addresses", status_code=201)
async def add_organization_address(organization_id: str, payload: OrganizationAddressInput, user: User) -> dict:
    require_org_admin(organization_id, user)
    result = database_client(user["access_token"]).table("organization_addresses").insert({"organization_id": organization_id, **payload.model_dump(mode="json")}).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Organization address could not be added")
    return result.data[0]


@router.post("/api/v1/organizations/{organization_id}/contacts", status_code=201)
async def add_organization_contact(organization_id: str, payload: OrganizationContactInput, user: User) -> dict:
    require_org_admin(organization_id, user)
    result = database_client(user["access_token"]).table("organization_contacts").insert({"organization_id": organization_id, **payload.model_dump(mode="json")}).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Organization contact could not be added")
    return result.data[0]


@router.post("/api/v1/organizations/{organization_id}/documents", status_code=201)
async def add_organization_document(organization_id: str, payload: OrganizationDocumentInput, user: User) -> dict:
    require_org_admin(organization_id, user)
    result = database_client(user["access_token"]).table("organization_documents").insert({"organization_id": organization_id, "uploaded_by": user["id"], **payload.model_dump(mode="json")}).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Organization document could not be registered")
    return result.data[0]


@router.post("/api/v1/organizations/{organization_id}/invitations", status_code=201)
async def create_organization_invitation(organization_id: str, payload: OrganizationInvitationInput, user: User) -> dict:
    require_org_admin(organization_id, user)
    client = database_client(user["access_token"])
    token = secrets.token_urlsafe(32)
    invitation = {
        "organization_id": organization_id,
        "email": payload.email.strip().lower() if payload.email else None,
        "phone": payload.phone.strip() if payload.phone else None,
        "role": payload.role,
        "invited_by": user["id"],
        "token_hash": hashlib.sha256(token.encode()).hexdigest(),
    }
    result = client.table("organization_invitations").insert(invitation).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Invitation could not be created")
    return {"invitation": result.data[0], "token": token}


@router.post("/api/v1/invitations/{token}/accept")
async def accept_organization_invitation(token: str, user: User) -> dict:
    client = database_client(user["access_token"])
    try:
        result = client.rpc(
            "accept_organization_invitation",
            {"p_token_hash": hashlib.sha256(token.encode()).hexdigest()},
        ).execute()
    except APIError as error:
        error_status = {
            "P0002": (404, "Invitation not found"),
            "P0003": (410, "Invitation has expired"),
            "P0004": (409, "Invitation is no longer active or the account is already a member"),
            "42501": (403, "Invitation contact does not match the signed-in account"),
            "22023": (400, "Invitation role is invalid"),
        }.get(error.code)
        if error_status:
            raise HTTPException(status_code=error_status[0], detail=error_status[1]) from error
        raise
    if not result.data:
        raise HTTPException(status_code=400, detail="Invitation could not be accepted")
    return result.data


@router.get("/api/v1/organizations/{organization_id}/members")
async def list_members(organization_id: str, user: User) -> list[dict]:
    client = database_client(user["access_token"])
    membership = client.table("org_members").select("role").eq("org_id", organization_id).eq("user_id", user["id"]).maybe_single().execute()
    if not membership.data:
        raise HTTPException(status_code=404, detail="Organization not found")
    return client.table("org_members").select("org_id,user_id,role,created_at").eq("org_id", organization_id).execute().data or []


@router.patch("/api/v1/organizations/{organization_id}/members/{member_user_id}")
async def update_member_role(organization_id: str, member_user_id: str, payload: MembershipUpdateInput, user: User) -> dict:
    require_org_admin(organization_id, user)
    if member_user_id == user["id"]:
        raise HTTPException(status_code=409, detail="You cannot change your own organization role")
    client = database_client(user["access_token"])
    current = client.table("org_members").select("role").eq("org_id", organization_id).eq("user_id", member_user_id).maybe_single().execute()
    if not current.data:
        raise HTTPException(status_code=404, detail="Member not found")
    if current.data["role"] == "owner":
        raise HTTPException(status_code=409, detail="Organization ownership cannot be changed through member role updates")
    result = client.table("org_members").update({"role": payload.role}).eq("org_id", organization_id).eq("user_id", member_user_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Member not found")
    return result.data[0]


@router.post("/api/v1/organizations/{organization_id}/transfer-ownership")
async def transfer_organization_ownership(organization_id: UUID, payload: OwnershipTransferInput, user: User) -> dict:
    try:
        result = database_client(user["access_token"]).rpc(
            "transfer_organization_ownership",
            {
                "p_organization_id": str(organization_id),
                "p_new_owner_id": str(payload.new_owner_user_id),
            },
        ).execute()
    except APIError as error:
        error_status = {
            "P0002": (404, "Organization not found"),
            "42501": (403, "Only the organization owner can transfer ownership"),
            "22023": (422, "The new owner must be an existing organization member"),
        }.get(error.code)
        if error_status:
            raise HTTPException(status_code=error_status[0], detail=error_status[1]) from error
        raise
    if not result.data:
        raise HTTPException(status_code=400, detail="Organization ownership could not be transferred")
    return result.data


@router.get("/api/v1/documents")
async def list_documents(user: User) -> list[dict]:
    result = database_client(user["access_token"]).table("profile_documents").select("id,storage_path,original_name,mime_type,size_bytes,visibility,created_at").eq("profile_id", user["id"]).order("created_at", desc=True).execute()
    return result.data or []


@router.post("/api/v1/documents", status_code=201)
async def create_document(payload: DocumentCreate, user: User) -> dict:
    result = database_client(user["access_token"]).table("profile_documents").insert({**payload.model_dump(), "profile_id": user["id"]}).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Document could not be registered")
    return result.data[0]


@router.patch("/api/v1/documents/{document_id}")
async def update_document(document_id: str, payload: DocumentUpdate, user: User) -> dict:
    result = database_client(user["access_token"]).table("profile_documents").update(payload.model_dump()).eq("id", document_id).eq("profile_id", user["id"]).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Document not found")
    return result.data[0]


@router.delete("/api/v1/documents/{document_id}")
async def delete_document(document_id: str, user: User) -> dict:
    result = database_client(user["access_token"]).table("profile_documents").delete().eq("id", document_id).eq("profile_id", user["id"]).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Document not found")
    return {"deleted": True}


@router.get("/api/v1/privacy/consents")
async def list_my_consents(user: User) -> list[dict]:
    result = database_client(user["access_token"]).table("consent_events").select("id,event_id,action,fields_shared,consent_version,purpose,occurred_at").eq("user_id", user["id"]).order("occurred_at", desc=True).execute()
    return result.data or []


@router.post("/api/v1/privacy/consents/{event_id}/revoke")
async def revoke_event_consent(event_id: str, user: User) -> dict:
    client = database_client(user["access_token"])
    active = client.table("consents").select("fields_shared,consent_version,purpose").eq("user_id", user["id"]).eq("event_id", event_id).maybe_single().execute()
    if not active.data:
        raise HTTPException(status_code=404, detail="Consent not found")
    result = client.table("consents").update({"revoked_at": datetime.now(UTC).isoformat()}).eq("user_id", user["id"]).eq("event_id", event_id).execute()
    client.table("consent_events").insert({
        "user_id": user["id"],
        "event_id": event_id,
        "action": "revoked",
        "fields_shared": active.data.get("fields_shared", []),
        "consent_version": active.data.get("consent_version", "v1"),
        "purpose": active.data.get("purpose", "event_registration"),
    }).execute()
    return {"revoked": bool(result.data)}


@router.get("/api/v1/privacy/export")
async def export_my_data(user: User) -> dict:
    client = database_client(user["access_token"])
    profile = client.table("profiles").select("id,full_name,phone,location,extra,account_type,first_name,last_name,preferred_name,bio,nationality,preferred_language,accessibility_needs,notification_preferences,created_at,updated_at").eq("id", user["id"]).maybe_single().execute()
    documents = client.table("profile_documents").select("id,original_name,mime_type,size_bytes,visibility,created_at").eq("profile_id", user["id"]).execute()
    consents = client.table("consent_events").select("id,event_id,action,fields_shared,consent_version,purpose,occurred_at").eq("user_id", user["id"]).order("occurred_at", desc=True).execute()
    tickets = client.table("tickets").select("id,event_id,service_id,number,status,joined_at,called_at,served_at").eq("user_id", user["id"]).order("joined_at", desc=True).execute()
    return {"exported_at": datetime.now(UTC).isoformat(), "profile": _public_profile(profile.data, user["id"]), "documents": documents.data or [], "consents": consents.data or [], "tickets": tickets.data or []}


@router.post("/api/v1/privacy/deletion-requests", status_code=201)
async def request_data_deletion(payload: DeletionRequestInput, user: User) -> dict:
    client = database_client(user["access_token"])
    existing = client.table("data_requests").select("id,status,created_at").eq("user_id", user["id"]).eq("request_type", "deletion").eq("status", "pending").maybe_single().execute()
    if existing.data:
        return existing.data
    result = client.table("data_requests").insert({"user_id": user["id"], "request_type": "deletion", "reason": payload.reason}).execute()
    if not result.data:
        raise HTTPException(status_code=400, detail="Deletion request could not be created")
    return result.data[0]

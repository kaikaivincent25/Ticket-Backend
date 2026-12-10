import asyncio
from unittest.mock import patch

from app.models.accounts import OrganizationCreateInput, OrganizationInvitationInput
from app.routes import create_organization, list_organizations
from pydantic import ValidationError


class _Result:
    def __init__(self, data):
        self.data = data


class _Builder:
    def __init__(self, data):
        self.data = data
        self.inserted = None

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def insert(self, payload):
        self.inserted = payload
        return self

    def execute(self):
        if self.inserted is not None:
            return _Result([self.inserted | {"id": "new-organization"}])
        return _Result(self.data)


class _Client:
    def __init__(self, memberships=None):
        self.memberships = memberships or []

    def table(self, name):
        if name == "org_members":
            return _Builder(self.memberships)
        return _Builder([])


def test_visitor_persona_can_create_organization():
    client = _Client()
    user = {"id": "user-1", "access_token": "token"}
    payload = OrganizationCreateInput(name="Community Group", slug="community-group")

    with patch("app.routes.database_client", return_value=client):
        result = asyncio.run(create_organization(payload, user))

    assert result["id"] == "new-organization"
    assert result["owner_id"] == user["id"]


def test_organization_membership_uses_frontend_contract_key():
    client = _Client([{"org_id": "org-1", "role": "staff", "organizations": {"name": "Community"}}])

    with patch("app.routes.database_client", return_value=client):
        result = asyncio.run(list_organizations({"id": "user-1", "access_token": "token"}))

    assert result == [{"organization_id": "org-1", "role": "staff", "organizations": {"name": "Community"}}]


def test_invitation_requires_exactly_one_supported_contact():
    try:
        OrganizationInvitationInput()
    except ValidationError:
        pass
    else:
        raise AssertionError("An invitation without a contact must be rejected")

    try:
        OrganizationInvitationInput(email="person@example.com", phone="+254700000000")
    except ValidationError:
        pass
    else:
        raise AssertionError("An invitation with two contact channels must be rejected")


def test_phone_invitation_requires_e164_format():
    try:
        OrganizationInvitationInput(phone="0700000000")
    except ValidationError:
        pass
    else:
        raise AssertionError("Phone invitations must use the authenticated phone format")

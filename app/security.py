from collections.abc import Awaitable, Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from supabase import Client, create_client

from .config import SUPABASE_ANON_KEY, SUPABASE_URL
from .core.database import database_client

bearer_scheme = HTTPBearer(auto_error=False)


def _supabase_client() -> Client:
    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        raise HTTPException(status_code=503, detail="Supabase is not configured")
    return create_client(SUPABASE_URL, SUPABASE_ANON_KEY)


async def require_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    try:
        response = _supabase_client().auth.get_user(credentials.credentials)
    except Exception as error:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token") from error
    if response.user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    return {
        "id": str(response.user.id),
        "email": response.user.email,
        "phone": getattr(response.user, "phone", None),
        "access_token": credentials.credentials,
    }


def require_org_role(user: dict, org_id: str, roles: tuple[str, ...]) -> dict:
    result = database_client(user["access_token"]).table("org_members").select("role").eq("org_id", org_id).eq("user_id", user["id"]).maybe_single().execute()
    if not result.data or result.data["role"] not in roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Organization permission required")
    return result.data

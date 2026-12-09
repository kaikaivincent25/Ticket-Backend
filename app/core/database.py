from supabase import Client, create_client

from ..config import SUPABASE_ANON_KEY, SUPABASE_URL


def database_client(access_token: str) -> Client:
    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        raise RuntimeError("Supabase is not configured")
    client = create_client(SUPABASE_URL, SUPABASE_ANON_KEY)
    client.postgrest.auth(access_token)
    return client


def public_database_client() -> Client:
    """Return an unauthenticated client for explicitly public event data."""
    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        raise RuntimeError("Supabase is not configured")
    return create_client(SUPABASE_URL, SUPABASE_ANON_KEY)

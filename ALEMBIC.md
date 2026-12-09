# Alembic migrations

The SQL files in migrations/ are the initial Supabase schema because they configure Auth, Storage, RLS, and security-definer functions.

Apply these files to a new Supabase project in order:
1. 001_profiles.sql
2. 002_profile_documents.sql
3. 003_organizations.sql

Then upgrade the database:

    alembic upgrade head

The first Alembic revision now applies the profile, event, and document schema
needed by the API. For future backend-only schema changes:

    alembic revision -m "describe the change"
    alembic upgrade head

Alembic reads DATABASE_URL from backend/.env. Do not commit .env or put service-role credentials in migration files.

"""Bring the live database in line with the event/profile API.

The project originally kept Supabase SQL outside Alembic. That made
``alembic upgrade head`` succeed without applying the tables used by the API.
This revision is intentionally idempotent so it can repair an existing
development database safely.
"""

from alembic import op


revision = "20261204_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.profiles ADD COLUMN IF NOT EXISTS location text")
    op.execute("ALTER TABLE public.events ADD COLUMN IF NOT EXISTS event_type text NOT NULL DEFAULT 'general'")
    op.execute("ALTER TABLE public.events ADD COLUMN IF NOT EXISTS description text")
    op.execute("ALTER TABLE public.events ADD COLUMN IF NOT EXISTS venue text")
    op.execute("ALTER TABLE public.events ADD COLUMN IF NOT EXISTS program_url text")
    op.execute("ALTER TABLE public.events ADD COLUMN IF NOT EXISTS program_name text")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.profile_documents (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          profile_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
          storage_path text NOT NULL UNIQUE,
          original_name text NOT NULL,
          mime_type text NOT NULL,
          size_bytes bigint NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 10485760),
          visibility text NOT NULL DEFAULT 'private'
            CHECK (visibility IN ('private', 'approved_organizations')),
          created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("ALTER TABLE public.profile_documents ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        DO $$ BEGIN
          CREATE POLICY profile_documents_self ON public.profile_documents
            FOR ALL USING (auth.uid() = profile_id) WITH CHECK (auth.uid() = profile_id);
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON public.profile_documents TO authenticated")

    # Storage is optional in local Postgres, so only configure it when the
    # Supabase storage schema is present.
    op.execute(
        """
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'storage' AND table_name = 'buckets') THEN
            INSERT INTO storage.buckets (id, name, public)
            VALUES ('profile-documents', 'profile-documents', false)
            ON CONFLICT (id) DO NOTHING;
            INSERT INTO storage.buckets (id, name, public)
            VALUES ('event-programs', 'event-programs', true)
            ON CONFLICT (id) DO UPDATE SET public = true;
          END IF;
        END $$;
        """
    )


def downgrade() -> None:
    # Keep user data and public event metadata during rollback. This migration
    # is a compatibility repair rather than a destructive feature migration.
    pass

create table if not exists public.organizations (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete restrict,
  name text not null check (char_length(name) between 2 and 160),
  slug text not null unique check (slug ~ '^[a-z0-9]+(?:-[a-z0-9]+)*$'),
  created_at timestamptz not null default now()
);

create table if not exists public.organization_members (
  organization_id uuid not null references public.organizations(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null default 'staff' check (role in ('owner', 'admin', 'manager', 'staff', 'viewer')),
  created_at timestamptz not null default now(),
  primary key (organization_id, user_id)
);

create or replace function public.has_org_membership(target_org uuid, target_user uuid default auth.uid())
returns boolean language sql stable security definer set search_path = public
as $$
  select exists (
    select 1 from public.organization_members
    where organization_id = target_org and user_id = target_user
  );
$$;

create or replace function public.has_org_role(target_org uuid, allowed_roles text[], target_user uuid default auth.uid())
returns boolean language sql stable security definer set search_path = public
as $$
  select exists (
    select 1 from public.organization_members
    where organization_id = target_org and user_id = target_user and role = any(allowed_roles)
  );
$$;

alter table public.organizations enable row level security;
alter table public.organization_members enable row level security;

create policy "Members can read their organizations"
  on public.organizations for select using (public.has_org_membership(id));

create policy "Users can create organizations for themselves"
  on public.organizations for insert with check (auth.uid() = owner_id);

create policy "Organization admins can update organizations"
  on public.organizations for update using (public.has_org_role(id, array['owner', 'admin']));

create policy "Members can read organization membership"
  on public.organization_members for select using (public.has_org_membership(organization_id));

create policy "Organization admins can manage membership"
  on public.organization_members for insert with check (public.has_org_role(organization_id, array['owner', 'admin']));

create policy "Organization admins can remove membership"
  on public.organization_members for delete using (public.has_org_role(organization_id, array['owner', 'admin']));

create or replace function public.add_organization_owner()
returns trigger language plpgsql security definer set search_path = public
as $$
begin
  insert into public.organization_members (organization_id, user_id, role)
  values (new.id, new.owner_id, 'owner');
  return new;
end;
$$;

create or replace trigger on_organization_created
  after insert on public.organizations
  for each row execute procedure public.add_organization_owner();

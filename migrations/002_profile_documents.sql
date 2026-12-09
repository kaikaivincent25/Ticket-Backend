create table if not exists public.profile_documents (
  id uuid primary key default gen_random_uuid(),
  profile_id uuid not null references public.profiles(id) on delete cascade,
  storage_path text not null unique,
  original_name text not null,
  mime_type text not null,
  size_bytes bigint not null check (size_bytes > 0 and size_bytes <= 10485760),
  visibility text not null default 'private' check (visibility in ('private', 'approved_organizations')),
  created_at timestamptz not null default now()
);

alter table public.profile_documents enable row level security;

create policy "Users can read their own documents"
  on public.profile_documents for select using (auth.uid() = profile_id);

create policy "Users can create their own documents"
  on public.profile_documents for insert with check (auth.uid() = profile_id);

create policy "Users can delete their own documents"
  on public.profile_documents for delete using (auth.uid() = profile_id);

create policy "Users can update their own documents"
  on public.profile_documents for update using (auth.uid() = profile_id)
  with check (auth.uid() = profile_id);

insert into storage.buckets (id, name, public)
values ('profile-documents', 'profile-documents', false)
on conflict (id) do nothing;

create policy "Users can manage their own document files"
  on storage.objects for all to authenticated
  using (bucket_id = 'profile-documents' and (storage.foldername(name))[1] = auth.uid()::text)
  with check (bucket_id = 'profile-documents' and (storage.foldername(name))[1] = auth.uid()::text);

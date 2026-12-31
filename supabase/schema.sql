-- ===========================================================================
-- Notive — Supabase schema
--
-- Run this once in the Supabase SQL editor (Dashboard → SQL Editor → New query
-- → paste → Run). It creates the tables, enables Row Level Security so every
-- user can only ever read/write their own rows, and adds a private storage
-- bucket for the (optional) audio clips.
--
-- The Streamlit app talks to Supabase with the *anon/publishable* key only.
-- The service_role key is never shipped to the client; RLS is what keeps each
-- user's data private.
-- ===========================================================================

-- --- extensions ------------------------------------------------------------
create extension if not exists "pgcrypto";   -- gen_random_uuid()

-- --- recordings ------------------------------------------------------------
-- One row per processed clip. `audio_path` points at a file in the private
-- `recordings` storage bucket (nullable — audio storage is optional).
create table if not exists public.recordings (
    id          uuid primary key default gen_random_uuid(),
    user_id     uuid not null references auth.users (id) on delete cascade,
    filename    text not null default 'recording.wav',
    mime        text not null default 'audio/wav',
    size_bytes  bigint not null default 0,
    duration    numeric not null default 0,
    audio_path  text,                                   -- storage object path, or null
    created_at  timestamptz not null default now()
);

create index if not exists recordings_user_created_idx
    on public.recordings (user_id, created_at desc);

-- --- notes -----------------------------------------------------------------
-- One row per conversation. Holds the transcript (segments) and the structured
-- notes as JSONB, plus a few extracted columns for listing/searching history.
create table if not exists public.notes (
    id             uuid primary key default gen_random_uuid(),
    user_id        uuid not null references auth.users (id) on delete cascade,
    recording_id   uuid references public.recordings (id) on delete set null,
    title          text not null default 'Untitled note',
    language       text,
    duration       numeric not null default 0,
    word_count     integer not null default 0,
    speaker_count  integer not null default 0,
    stt_provider   text,
    stt_model      text,
    diarized       boolean not null default false,
    transcript     jsonb not null default '[]'::jsonb,   -- list[Segment]
    notes          jsonb not null default '{}'::jsonb,   -- Notes object
    warnings       jsonb not null default '[]'::jsonb,
    created_at     timestamptz not null default now(),
    updated_at     timestamptz not null default now()
);

create index if not exists notes_user_created_idx
    on public.notes (user_id, created_at desc);
-- Case-insensitive title search for the history view.
create index if not exists notes_title_lower_idx
    on public.notes (lower(title) text_pattern_ops);

-- Keep updated_at fresh on every update.
create or replace function public.touch_updated_at()
returns trigger language plpgsql as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

drop trigger if exists notes_touch_updated_at on public.notes;
create trigger notes_touch_updated_at
    before update on public.notes
    for each row execute function public.touch_updated_at();

-- --- Row Level Security ----------------------------------------------------
alter table public.recordings enable row level security;
alter table public.notes      enable row level security;

-- A user may only see and change rows they own.
drop policy if exists "recordings are owner-only" on public.recordings;
create policy "recordings are owner-only" on public.recordings
    for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "notes are owner-only" on public.notes;
create policy "notes are owner-only" on public.notes
    for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- --- Storage: private bucket for audio clips -------------------------------
-- Files are stored under "<user_id>/<recording_id>.mp3". Storage RLS restricts
-- each user to their own folder.
insert into storage.buckets (id, name, public)
values ('recordings', 'recordings', false)
on conflict (id) do nothing;

drop policy if exists "recordings bucket: owner read" on storage.objects;
create policy "recordings bucket: owner read" on storage.objects
    for select using (
        bucket_id = 'recordings'
        and (storage.foldername(name))[1] = auth.uid()::text
    );

drop policy if exists "recordings bucket: owner write" on storage.objects;
create policy "recordings bucket: owner write" on storage.objects
    for insert with check (
        bucket_id = 'recordings'
        and (storage.foldername(name))[1] = auth.uid()::text
    );

drop policy if exists "recordings bucket: owner update" on storage.objects;
create policy "recordings bucket: owner update" on storage.objects
    for update using (
        bucket_id = 'recordings'
        and (storage.foldername(name))[1] = auth.uid()::text
    );

drop policy if exists "recordings bucket: owner delete" on storage.objects;
create policy "recordings bucket: owner delete" on storage.objects
    for delete using (
        bucket_id = 'recordings'
        and (storage.foldername(name))[1] = auth.uid()::text
    );

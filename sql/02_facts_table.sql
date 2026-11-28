-- 02_facts_table.sql
-- Creates the `facts` table for the Digital Twin console (PLAN.md, step 2).
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run.
-- Safe to re-run.
--
-- Access model:
--   * The Discord bot uses the secret service key, which bypasses RLS (full access).
--   * The public site uses the publishable key and can only read rows that are
--     visibility = 'public' AND status = 'active'. Owner-only facts are invisible to it.
--   * No insert/update/delete policy exists for the public key, so it cannot write.
--     (Visitor submissions are added in Milestone 2 with a narrowly scoped policy.)

create table if not exists public.facts (
    id            bigint generated always as identity primary key,
    text          text not null
                       check (length(btrim(text)) between 1 and 1000),
    topic         text not null
                       check (topic in ('projects', 'experience', 'education',
                                        'skills', 'availability', 'contact', 'personal')),
    visibility    text not null default 'owner_only'
                       check (visibility in ('owner_only', 'public')),
    status        text not null default 'active'
                       check (status in ('active', 'pending', 'superseded', 'rejected')),
    source        text not null default 'owner'
                       check (source in ('owner', 'visitor', 'interviewer')),
    -- When a fact is updated, the new row points at the row it replaced (history chain).
    supersedes_id bigint references public.facts (id),
    created_at    timestamptz not null default now()
);

create index if not exists facts_visibility_status_idx
    on public.facts (visibility, status);

alter table public.facts enable row level security;

drop policy if exists "public read public active facts" on public.facts;
create policy "public read public active facts"
    on public.facts for select to anon
    using (visibility = 'public' and status = 'active');

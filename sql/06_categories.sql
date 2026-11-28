-- 06_categories.sql
-- Category tree (Genre > Sub-genre > Item) for facts. PLAN.md section H.
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run.
-- Safe to re-run.
--
-- Access model: only the Discord bot (service key) can read or write categories.
-- The public key gets NO access, so category names can never hint at owner-only facts.

create table if not exists public.categories (
    id          bigint generated always as identity primary key,
    name        text not null check (length(btrim(name)) between 1 and 40),
    parent_id   bigint references public.categories (id),
    status      text not null default 'active' check (status in ('active', 'rejected')),
    created_at  timestamptz not null default now()
);

-- One active category per name under the same parent (case-insensitive).
create unique index if not exists categories_unique_active_idx
    on public.categories (lower(name), coalesce(parent_id, 0)) where status = 'active';

alter table public.categories enable row level security;
-- No policies: the public key cannot read or write categories.

-- Each fact may sit in one category (usually the deepest level).
alter table public.facts
    add column if not exists category_id bigint references public.categories (id);

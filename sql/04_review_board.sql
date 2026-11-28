-- 04_review_board.sql
-- Step 3 follow-up (PLAN.md section E2): review cards and owner-defined keywords.
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run.
-- Safe to re-run.

-- Review-card bookkeeping on the not-understood queue.
alter table public.unknown_terms
    add column if not exists review_message_id  text,     -- Discord message id of the card
    add column if not exists posted_seen_count  integer,  -- count shown on the card (to know when to edit it)
    add column if not exists suggestion         text;     -- NULL = not tried yet, '' = tried, no suggestion

-- Words the owner has taught the bot as new keywords for a topic.
create table if not exists public.custom_keywords (
    id          bigint generated always as identity primary key,
    keyword     text not null check (length(btrim(keyword)) between 1 and 60),
    topic       text not null
                     check (topic in ('projects', 'experience', 'education',
                                      'skills', 'availability', 'contact', 'personal')),
    status      text not null default 'active'
                     check (status in ('active', 'rejected')),
    created_at  timestamptz not null default now()
);

create unique index if not exists custom_keywords_active_idx
    on public.custom_keywords (lower(keyword)) where status = 'active';

alter table public.custom_keywords enable row level security;

-- The public site reads owner-approved keywords so visitors get the same word matching.
drop policy if exists "public read approved keywords" on public.custom_keywords;
create policy "public read approved keywords"
    on public.custom_keywords for select to anon
    using (status = 'active');

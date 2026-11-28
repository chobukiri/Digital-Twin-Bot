-- 03_vocab_and_proposals.sql
-- Tables for step 3 (PLAN.md sections D and E, design choice 2).
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run.
-- Safe to re-run.
--
-- Access model:
--   * The Discord bot (service key) has full access.
--   * The public site (publishable key) may only READ owner-approved aliases
--     (status = 'active'), so visitor questions get the same word matching.
--   * unknown_terms and proposals are invisible to the public key.

-- ---------------------------------------------------------------------------
-- D. Learned words: alias -> canonical term
-- ---------------------------------------------------------------------------
create table if not exists public.term_aliases (
    id          bigint generated always as identity primary key,
    alias       text not null check (length(btrim(alias)) between 1 and 60),
    canonical   text not null check (length(btrim(canonical)) between 1 and 60),
    status      text not null default 'active'
                     check (status in ('active', 'pending', 'rejected')),
    created_by  text not null default 'owner'
                     check (created_by in ('owner', 'visitor', 'interviewer')),
    created_at  timestamptz not null default now()
);

-- Only one ACTIVE meaning per alias (old meanings are kept as 'rejected').
create unique index if not exists term_aliases_active_alias_idx
    on public.term_aliases (lower(alias)) where status = 'active';

alter table public.term_aliases enable row level security;

drop policy if exists "public read approved aliases" on public.term_aliases;
create policy "public read approved aliases"
    on public.term_aliases for select to anon
    using (status = 'active');

-- ---------------------------------------------------------------------------
-- E. Words the bot did not understand, waiting for owner review
-- ---------------------------------------------------------------------------
create table if not exists public.unknown_terms (
    id                bigint generated always as identity primary key,
    term              text not null check (length(btrim(term)) between 1 and 60),
    example_question  text,
    seen_count        integer not null default 1,
    status            text not null default 'pending'
                           check (status in ('pending', 'mapped', 'ignored')),
    mapped_to         text,
    source            text not null default 'owner'
                           check (source in ('owner', 'visitor', 'interviewer')),
    created_at        timestamptz not null default now(),
    updated_at        timestamptz not null default now()
);

create unique index if not exists unknown_terms_pending_term_idx
    on public.unknown_terms (lower(term)) where status = 'pending';

alter table public.unknown_terms enable row level security;
-- No policies: public key has no access.

-- ---------------------------------------------------------------------------
-- Proposals waiting for the owner's button press (expire after 48 hours)
-- ---------------------------------------------------------------------------
create table if not exists public.proposals (
    id           bigint generated always as identity primary key,
    kind         text not null check (kind in ('alias', 'fact')),
    payload      jsonb not null,
    status       text not null default 'pending'
                      check (status in ('pending', 'approved', 'cancelled', 'expired')),
    created_at   timestamptz not null default now(),
    expires_at   timestamptz not null default (now() + interval '48 hours'),
    resolved_at  timestamptz
);

alter table public.proposals enable row level security;
-- No policies: public key has no access.

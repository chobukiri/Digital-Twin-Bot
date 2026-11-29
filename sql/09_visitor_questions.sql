-- 09_visitor_questions.sql
-- The public site's outbox for questions it couldn't answer (PLAN.md step 8, M2.3).
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run.
-- Safe to re-run. Until it is run, the site still answers; it just can't forward questions.
--
-- Access model:
--   * The public (publishable) key may only INSERT, and only the `question` and `kind` columns.
--     Every other column takes its default, and the policy below checks the row anyway.
--     It can't read, change or delete any row, not even the one it just wrote.
--   * The Discord bot (service key) reads new rows every 45 seconds, turns each into a card in
--     #twin-review (repeats are merged into one card) and marks the row as handled.
-- Visitor text is untrusted (M2.2): it is only ever shown inert and wrapped as data in prompts.

create table if not exists public.visitor_questions (
    id           bigint generated always as identity primary key,
    question     text not null check (length(btrim(question)) between 1 and 500),
    kind         text check (kind in ('no_info', 'not_understood')),
    source       text not null default 'visitor' check (source in ('visitor', 'interviewer')),
    status       text not null default 'new' check (status in ('new', 'forwarded', 'merged', 'skipped')),
    proposal_id  bigint,  -- the card's proposal (forwarded or merged into)
    created_at   timestamptz not null default now(),
    handled_at   timestamptz
);

create index if not exists visitor_questions_new_idx on public.visitor_questions (id) where status = 'new';

alter table public.visitor_questions enable row level security;

-- Column-level: the public key can supply only these two columns.
revoke all on public.visitor_questions from anon, authenticated;
grant insert (question, kind) on public.visitor_questions to anon, authenticated;

drop policy if exists "visitors can submit a question" on public.visitor_questions;
create policy "visitors can submit a question"
    on public.visitor_questions for insert
    to anon, authenticated
    with check (
        status = 'new' and source = 'visitor' and proposal_id is null and handled_at is null
        and length(btrim(question)) between 1 and 500
    );
-- No select / update / delete policies: the public key can't read or change anything here.

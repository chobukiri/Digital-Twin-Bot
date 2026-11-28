-- 05_auto_ignore.sql
-- Lets answer prompts be tracked (kind 'answer') and review words be auto-ignored
-- after 48 hours (status 'expired'). PLAN.md section E2.
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run.
-- Safe to re-run.

-- Proposals: add the 'answer' kind (the "teach the answer" prompts).
alter table public.proposals drop constraint if exists proposals_kind_check;
alter table public.proposals
    add constraint proposals_kind_check check (kind in ('alias', 'fact', 'answer'));

-- Review words: add the 'expired' status (auto-ignored after 48 hours with no decision).
alter table public.unknown_terms drop constraint if exists unknown_terms_status_check;
alter table public.unknown_terms
    add constraint unknown_terms_status_check
    check (status in ('pending', 'mapped', 'ignored', 'expired'));

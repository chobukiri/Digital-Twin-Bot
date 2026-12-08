-- 28_close_old_tables.sql
-- Closes the last two tables the publishable (anon) key could still read (security check, 2026-12-08).
--
-- code_vault and engineering_journal are old tables: nothing in the bot or the site reads or writes
-- them any more (2026-12-01), but sql/01 let the publishable key read every row. After this file the
-- publishable key can neither read nor change them. Their rows are kept; the owner can still see them
-- in the Supabase dashboard, and the service key (bypasses RLS) is unaffected.
--
-- RLS stays on with no anon policies = no anon access. Safe to re-run.

drop policy if exists "public read code_vault" on public.code_vault;
drop policy if exists "public read engineering_journal" on public.engineering_journal;

alter table public.code_vault enable row level security;
alter table public.engineering_journal enable row level security;

revoke all on public.code_vault from anon, authenticated;
revoke all on public.engineering_journal from anon, authenticated;

-- Check (should list no policies for these two tables):
-- select tablename, policyname from pg_policies where tablename in ('code_vault', 'engineering_journal');

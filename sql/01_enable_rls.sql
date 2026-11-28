-- 01_enable_rls.sql
-- Turns on row-level security for the existing tables.
--
-- RUN THIS ONLY AFTER:
--   1. SUPABASE_SERVICE_KEY is set in .env (Supabase dashboard > Project Settings > API
--      keys > the secret / service_role key).
--   2. You restarted the Discord bot and confirmed `!log test` still saves.
-- The service key bypasses RLS, so the bot keeps full write access. The public site
-- (publishable key) becomes read-only, except for logging visitor chat questions.
--
-- Safe to re-run: policies are dropped and recreated.

alter table public.code_vault          enable row level security;
alter table public.analytics_log       enable row level security;
alter table public.engineering_journal enable row level security;

-- code_vault: public site may read, nothing else.
drop policy if exists "public read code_vault" on public.code_vault;
create policy "public read code_vault"
    on public.code_vault for select to anon using (true);

-- analytics_log: public site may read (dashboard tab) and add visitor-chat events only.
drop policy if exists "public read analytics_log" on public.analytics_log;
create policy "public read analytics_log"
    on public.analytics_log for select to anon using (true);

drop policy if exists "public log visitor chat" on public.analytics_log;
create policy "public log visitor chat"
    on public.analytics_log for insert to anon
    with check (event_type = 'Visitor Chat');

-- engineering_journal: public site may read (stats + chat context), nothing else.
drop policy if exists "public read engineering_journal" on public.engineering_journal;
create policy "public read engineering_journal"
    on public.engineering_journal for select to anon using (true);

-- Known gap (tracked in PLAN.md): the public analytics tab still shows visitor chat text
-- because analytics_log is readable. Fixed in Milestone 2.

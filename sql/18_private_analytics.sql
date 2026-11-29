-- 18_private_analytics.sql
-- Makes analytics_log private (M2.5, decided 2026-11-29).
--
-- Before: the publishable key could read every row (sql/01), so visitors' questions and the
-- owner's `!log` notes were public, and the site showed them in a "Command Analytics" tab.
-- After: the publishable key can neither read nor insert. The site no longer logs there
-- (chat_messages keeps visitors' questions privately) and the tab is gone. The bot writes
-- with the service key, which bypasses RLS, so `!log` keeps working.
--
-- RLS stays on with no anon policies = no anon access. Safe to re-run.

drop policy if exists "public read analytics_log" on public.analytics_log;
drop policy if exists "public log visitor chat" on public.analytics_log;

alter table public.analytics_log enable row level security;

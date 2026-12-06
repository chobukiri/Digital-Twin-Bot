-- 27_bot_host.sql
-- Which computer runs the Discord bot (status_store.py writes it with every heartbeat), so a second
-- computer refuses to start while the first one was seen in the last minute. Made for the move to the
-- old laptop (PLAN.md "Later"): never two copies of the bot at once.
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run. Safe to re-run.
-- Until it is run, the bot works as before (it leaves the name out and does not check).
--
-- Access: unchanged. bot_status has no policies, so the public key still gets no access.

alter table public.bot_status add column if not exists host text;

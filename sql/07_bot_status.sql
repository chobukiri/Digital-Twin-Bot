-- 07_bot_status.sql
-- Is the bot running? One row, written by the bot every few seconds (status_store.py).
-- Read by the `/bot` command (supabase/functions/power-switch), which can answer even when the
-- PC is off, and which sets start_requested_at to ask a running-but-turned-off bot to turn on.
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run.
-- Safe to re-run.
--
-- Access model: only the bot and the edge function (both use the service key) can read or write.
-- The public key gets NO access.

create table if not exists public.bot_status (
    id                  integer primary key check (id = 1),
    state               text not null default 'quit'
                             check (state in ('on', 'sleep', 'off', 'quit')),
    last_seen           timestamptz,
    note                text,
    start_requested_at  timestamptz,
    updated_at          timestamptz not null default now()
);

insert into public.bot_status (id) values (1) on conflict (id) do nothing;

alter table public.bot_status enable row level security;
-- No policies: the public key cannot read or write bot_status.

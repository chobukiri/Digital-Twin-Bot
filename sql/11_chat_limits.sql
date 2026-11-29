-- 11_chat_limits.sql
-- Usage limits for the public site's chat, with the owner's permission for more (PLAN.md step 10, M2.4).
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run. Safe to re-run.
-- Until it is run, the site's chat refuses every message (it fails closed, so costs can't run away).
--
-- Limits (change them any time in the one row of chat_limit_settings):
--   * per_session_daily  20    messages per visitor (browser session) per day
--   * global_daily       200   messages per day across all visitors
--   * monthly_budget     3000  messages per month; nothing the owner approves can go past it
--   * max_open_requests  10    open "allow more?" requests at once (stops a flood of cards)
-- Days and months are Malaysia time.
--
-- Access model: the public key can't read or write any of these tables. It can only call
-- use_chat_message(session), which counts one message atomically and says whether it may be answered.
-- The Discord bot (service key) shows the requests as cards and records the owner's decisions.

create table if not exists public.chat_limit_settings (
    id                 int primary key default 1 check (id = 1),
    per_session_daily  int not null default 20   check (per_session_daily > 0),
    global_daily       int not null default 200  check (global_daily > 0),
    monthly_budget     int not null default 3000 check (monthly_budget > 0),
    max_open_requests  int not null default 10   check (max_open_requests >= 0),
    updated_at         timestamptz not null default now()
);
insert into public.chat_limit_settings (id) values (1) on conflict (id) do nothing;

create table if not exists public.chat_usage (           -- one row per visitor session per day
    session_id  text not null check (session_id ~ '^[A-Za-z0-9-]{8,64}$'),
    day         date not null,
    used        int  not null default 0,
    extra       int  not null default 0,                 -- granted by the owner (+10 each time)
    unlimited   boolean not null default false,          -- "Yes, for today"
    primary key (session_id, day)
);

create table if not exists public.chat_usage_daily (     -- all visitors together, per day
    day    date primary key,
    used   int not null default 0,
    extra  int not null default 0                        -- granted by the owner (+50 each time)
);

create table if not exists public.limit_requests (
    id                 bigint generated always as identity primary key,
    kind               text not null check (kind in ('session', 'global')),
    session_id         text,                             -- null for a 'global' request
    day                date not null,
    used               int  not null,
    status             text not null default 'pending'
                           check (status in ('pending', 'plus10', 'today', 'plus50', 'denied', 'expired')),
    review_message_id  text,
    created_at         timestamptz not null default now(),
    decided_at         timestamptz
);
create unique index if not exists limit_requests_one_open_idx
    on public.limit_requests (kind, coalesce(session_id, ''), day) where status = 'pending';

alter table public.chat_limit_settings enable row level security;
alter table public.chat_usage          enable row level security;
alter table public.chat_usage_daily    enable row level security;
alter table public.limit_requests      enable row level security;
revoke all on public.chat_limit_settings, public.chat_usage, public.chat_usage_daily, public.limit_requests
    from anon, authenticated;
-- No policies: only the service key (the bot) and the function below touch these tables.


-- Count one visitor message. Returns:
--   status  'ok' | 'session_limit' | 'global_limit' | 'monthly_budget'
--   request 'none' | 'pending' (the owner has been asked) | 'denied' (the owner said no today)
--   used, allowed: this session's count today and its current limit
create or replace function public.use_chat_message(p_session text)
returns table (status text, request text, used int, allowed int)
language plpgsql
volatile
security definer
set search_path = public, pg_temp
as $$
#variable_conflict use_column
declare
    s            public.chat_limit_settings%rowtype;
    d            date := (now() at time zone 'Asia/Kuala_Lumpur')::date;
    u            public.chat_usage%rowtype;
    g            public.chat_usage_daily%rowtype;
    month_used   int;
    open_count   int;
    req          text := 'none';
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    select * into s from public.chat_limit_settings where id = 1;

    -- The day's row is locked first, so all visitors are counted one at a time (no race past a limit).
    insert into public.chat_usage_daily (day) values (d) on conflict (day) do nothing;
    select * into g from public.chat_usage_daily where day = d for update;
    insert into public.chat_usage (session_id, day) values (p_session, d) on conflict (session_id, day) do nothing;
    select * into u from public.chat_usage where session_id = p_session and day = d for update;

    select coalesce(sum(x.used), 0) into month_used
    from public.chat_usage_daily x
    where x.day >= date_trunc('month', d)::date and x.day <= d;

    -- 1. The monthly budget: no approval can go past it.
    if month_used >= s.monthly_budget then
        return query select 'monthly_budget'::text, 'none'::text, u.used, s.per_session_daily + u.extra;
        return;
    end if;

    -- 2. All visitors together today. One request per day.
    if g.used >= s.global_daily + g.extra then
        if exists (select 1 from public.limit_requests r
                   where r.kind = 'global' and r.day = d and r.status = 'pending') then
            req := 'pending';
        elsif exists (select 1 from public.limit_requests r
                      where r.kind = 'global' and r.day = d and r.status = 'denied') then
            req := 'denied';
        else
            insert into public.limit_requests (kind, session_id, day, used) values ('global', null, d, g.used);
            req := 'pending';
        end if;
        return query select 'global_limit'::text, req, u.used, s.per_session_daily + u.extra;
        return;
    end if;

    -- 3. This visitor today.
    if not u.unlimited and u.used >= s.per_session_daily + u.extra then
        if exists (select 1 from public.limit_requests r
                   where r.kind = 'session' and r.session_id = p_session and r.day = d and r.status = 'pending') then
            req := 'pending';
        elsif exists (select 1 from public.limit_requests r
                      where r.kind = 'session' and r.session_id = p_session and r.day = d and r.status = 'denied') then
            req := 'denied';
        else
            select count(*) into open_count from public.limit_requests r where r.status = 'pending';
            if open_count < s.max_open_requests then
                insert into public.limit_requests (kind, session_id, day, used) values ('session', p_session, d, u.used);
                req := 'pending';
            end if;
        end if;
        return query select 'session_limit'::text, req, u.used, s.per_session_daily + u.extra;
        return;
    end if;

    -- 4. Allowed: count it.
    update public.chat_usage set used = chat_usage.used + 1 where session_id = p_session and day = d;
    update public.chat_usage_daily set used = chat_usage_daily.used + 1 where day = d;
    return query select 'ok'::text, 'none'::text, u.used + 1, s.per_session_daily + u.extra;
end;
$$;

revoke all on function public.use_chat_message(text) from public;
grant execute on function public.use_chat_message(text) to anon, authenticated, service_role;

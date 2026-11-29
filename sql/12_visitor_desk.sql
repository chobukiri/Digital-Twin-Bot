-- 12_visitor_desk.sql
-- The "visitor desk": a live card per visitor in #twin-review, handled by Supabase so it works even
-- when the PC is off (M2.4 follow-up, confirmed by the owner 2026-11-29). Needs sql/11 first.
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run. Safe to re-run.
-- Then run `python tools/setup_visitor_desk.py` (it fills desk_config and checks the setup).
--
-- How it fits together:
--   site  -> use_chat_message(session, question) counts a message and keeps the visitor's last
--            5 questions; chat_status(session) shows "N left" without counting; request_more(session)
--            is the visitor's "Request more" button.
--   DB    -> a trigger (pg_net) calls the Twin Power edge function whenever a visitor's count, grant
--            or request changes. The call carries desk_config.secret; the function checks it.
--   edge  -> posts or edits the visitor's card via the Twin Power bot, and handles its buttons:
--            +10 / +25 / +50 / Unlimited today / Custom... / No. Grants go through desk_grant().
-- The public key can still only call use_chat_message, chat_status and request_more.

create extension if not exists pg_net;

-- ---------------------------------------------------------------------------------------------
-- Columns and config
-- ---------------------------------------------------------------------------------------------
alter table public.chat_usage
    add column if not exists visitor_no       int,
    add column if not exists recent           jsonb not null default '[]'::jsonb,  -- newest first, max 5
    add column if not exists card_message_id  text,
    add column if not exists ping_message_id  text;
alter table public.chat_usage_daily
    add column if not exists card_message_id  text,
    add column if not exists ping_message_id  text;
alter table public.limit_requests add column if not exists amount int;
alter table public.limit_requests drop constraint if exists limit_requests_status_check;
alter table public.limit_requests add constraint limit_requests_status_check
    check (status in ('pending', 'plus10', 'today', 'plus50', 'granted', 'denied', 'expired'));

-- The owner's Discord status, written by the PC bot (only while it runs).
alter table public.bot_status
    add column if not exists owner_presence     text,
    add column if not exists owner_presence_at  timestamptz;

create table if not exists public.desk_config (
    id            int primary key default 1 check (id = 1),
    function_url  text,   -- https://<project>.supabase.co/functions/v1/power-switch (setup tool fills it)
    channel_id    text,   -- #twin-review
    secret        text not null default replace(gen_random_uuid()::text, '-', '') || replace(gen_random_uuid()::text, '-', ''),
    updated_at    timestamptz not null default now()
);
insert into public.desk_config (id) values (1) on conflict (id) do nothing;
alter table public.desk_config enable row level security;
revoke all on public.desk_config from anon, authenticated;


-- ---------------------------------------------------------------------------------------------
-- Shared helpers
-- ---------------------------------------------------------------------------------------------
create or replace function public.desk_today() returns date
language sql stable as $$ select (now() at time zone 'Asia/Kuala_Lumpur')::date $$;

create or replace function public.desk_month_used(d date) returns int
language sql stable security definer set search_path = public, pg_temp as $$
    select coalesce(sum(x.used), 0)::int from public.chat_usage_daily x
    where x.day >= date_trunc('month', d)::date and x.day <= d
$$;

-- What the next message would get, without counting it.
create or replace function public.desk_check(p_session text, d date)
returns table (status text, used int, allowed int, unlimited boolean)
language plpgsql stable security definer set search_path = public, pg_temp as $$
#variable_conflict use_column
declare
    s public.chat_limit_settings%rowtype;
    u_used int := 0; u_extra int := 0; u_unl boolean := false;
    g_used int := 0; g_extra int := 0;
begin
    select * into s from public.chat_limit_settings where id = 1;
    select cu.used, cu.extra, cu.unlimited into u_used, u_extra, u_unl
        from public.chat_usage cu where cu.session_id = p_session and cu.day = d;
    select cd.used, cd.extra into g_used, g_extra from public.chat_usage_daily cd where cd.day = d;
    u_used := coalesce(u_used, 0); u_extra := coalesce(u_extra, 0); u_unl := coalesce(u_unl, false);
    g_used := coalesce(g_used, 0); g_extra := coalesce(g_extra, 0);
    if public.desk_month_used(d) >= s.monthly_budget then
        return query select 'monthly_budget'::text, u_used, s.per_session_daily + u_extra, u_unl; return;
    end if;
    if g_used >= s.global_daily + g_extra then
        return query select 'global_limit'::text, u_used, s.per_session_daily + u_extra, u_unl; return;
    end if;
    if not u_unl and u_used >= s.per_session_daily + u_extra then
        return query select 'session_limit'::text, u_used, s.per_session_daily + u_extra, u_unl; return;
    end if;
    return query select 'ok'::text, u_used, s.per_session_daily + u_extra, u_unl;
end $$;

-- The visitor's request state today: pending | denied | none.
create or replace function public.desk_request_state(p_kind text, p_session text, d date) returns text
language sql stable security definer set search_path = public, pg_temp as $$
    select case
        when exists (select 1 from public.limit_requests r where r.kind = p_kind
                     and coalesce(r.session_id, '') = coalesce(p_session, '') and r.day = d and r.status = 'pending')
            then 'pending'
        when exists (select 1 from public.limit_requests r where r.kind = p_kind
                     and coalesce(r.session_id, '') = coalesce(p_session, '') and r.day = d and r.status = 'denied')
            then 'denied'
        else 'none' end
$$;

-- Ask the owner (once): returns the request state afterwards.
create or replace function public.desk_ask(p_kind text, p_session text, d date, p_used int) returns text
language plpgsql security definer set search_path = public, pg_temp as $$
declare
    state text := public.desk_request_state(p_kind, p_session, d);
    cap int;
begin
    if state <> 'none' then return state; end if;
    select max_open_requests into cap from public.chat_limit_settings where id = 1;
    if p_kind = 'session'
       and (select count(*) from public.limit_requests r where r.status = 'pending' and r.day = d) >= cap then
        return 'none';  -- too many open requests: no new card (flood guard)
    end if;
    insert into public.limit_requests (kind, session_id, day, used) values (p_kind, p_session, d, p_used);
    return 'pending';
end $$;

-- A visitor's row for today (numbered "Visitor N" in the order they arrived).
create or replace function public.desk_usage_row(p_session text, d date) returns void
language plpgsql security definer set search_path = public, pg_temp as $$
begin
    insert into public.chat_usage (session_id, day) values (p_session, d) on conflict (session_id, day) do nothing;
    if found then
        update public.chat_usage set visitor_no = (select count(*) from public.chat_usage c where c.day = d)
        where session_id = p_session and day = d;
    end if;
end $$;


-- ---------------------------------------------------------------------------------------------
-- The site's three calls (public key)
-- ---------------------------------------------------------------------------------------------
drop function if exists public.use_chat_message(text);

-- Count one visitor message. status: ok | session_limit | global_limit | monthly_budget;
-- request: none | pending | denied; used / allowed: this visitor today (allowed is null = unlimited).
create or replace function public.use_chat_message(p_session text, p_question text default null)
returns table (status text, request text, used int, allowed int)
language plpgsql volatile security definer set search_path = public, pg_temp as $$
#variable_conflict use_column
declare
    d    date := public.desk_today();
    st   text;
    u    public.chat_usage%rowtype;
    g    public.chat_usage_daily%rowtype;
    req  text := 'none';
    q    text := left(regexp_replace(coalesce(p_question, ''), '\s+', ' ', 'g'), 200);
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    -- The day's row is locked first, so all visitors are counted one at a time.
    insert into public.chat_usage_daily (day) values (d) on conflict (day) do nothing;
    select * into g from public.chat_usage_daily where day = d for update;
    perform public.desk_usage_row(p_session, d);
    select * into u from public.chat_usage where session_id = p_session and day = d for update;

    select c.status into st from public.desk_check(p_session, d) c;
    if st = 'global_limit' then
        req := public.desk_ask('global', null, d, g.used);
    elsif st = 'session_limit' then
        req := public.desk_ask('session', p_session, d, u.used);
    end if;
    if st <> 'ok' then
        return query select st, req, u.used, case when u.unlimited then null else
            (select per_session_daily from public.chat_limit_settings where id = 1) + u.extra end;
        return;
    end if;

    update public.chat_usage set
        used = chat_usage.used + 1,
        recent = case when q = '' then chat_usage.recent else coalesce((
            select jsonb_agg(x.e order by x.n) from jsonb_array_elements(
                jsonb_build_array(to_jsonb(q)) || chat_usage.recent) with ordinality as x(e, n)
            where x.n <= 5), '[]'::jsonb) end
    where session_id = p_session and day = d;
    update public.chat_usage_daily set used = chat_usage_daily.used + 1 where day = d;
    return query select 'ok'::text, public.desk_request_state('session', p_session, d), u.used + 1,
        case when u.unlimited then null else
            (select per_session_daily from public.chat_limit_settings where id = 1) + u.extra end;
end $$;

-- "N left" for the site, without counting. owner_online: the PC bot saw the owner online in the
-- last 90 seconds (nothing else about the owner is returned).
create or replace function public.chat_status(p_session text)
returns table (status text, request text, used int, allowed int, owner_online boolean)
language plpgsql stable security definer set search_path = public, pg_temp as $$
#variable_conflict use_column
declare
    d date := public.desk_today();
    c record;
    online boolean;
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    select * into c from public.desk_check(p_session, d);
    select coalesce(b.owner_presence = 'online' and b.owner_presence_at > now() - interval '90 seconds', false)
        into online from public.bot_status b where b.id = 1;
    return query select c.status,
        case when c.status = 'global_limit' then public.desk_request_state('global', null, d)
             else public.desk_request_state('session', p_session, d) end,
        c.used, case when c.unlimited then null else c.allowed end, coalesce(online, false);
end $$;

-- The visitor's "Request more" button. Returns pending | denied | none (none = too many open requests).
create or replace function public.request_more(p_session text) returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    d date := public.desk_today();
    used_now int;
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    perform public.desk_usage_row(p_session, d);
    select cu.used into used_now from public.chat_usage cu where cu.session_id = p_session and cu.day = d;
    return public.desk_ask('session', p_session, d, used_now);
end $$;


-- ---------------------------------------------------------------------------------------------
-- The owner's side (service key only: the edge function and the PC bot)
-- ---------------------------------------------------------------------------------------------
-- p_action: add (p_amount 1-1000 more messages today) | unlimited | deny. Returns a short result:
-- ok | expired (that day is over) | bad. Any open request is resolved with the decision.
create or replace function public.desk_grant(p_kind text, p_session text, p_day date, p_action text, p_amount int default null)
returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
    if p_day <> public.desk_today() then
        update public.limit_requests set status = 'expired', decided_at = now()
        where kind = p_kind and coalesce(session_id, '') = coalesce(p_session, '') and day = p_day and status = 'pending';
        return 'expired';
    end if;
    if p_action = 'add' and (p_amount is null or p_amount < 1 or p_amount > 1000) then return 'bad'; end if;
    if p_action not in ('add', 'unlimited', 'deny') or (p_kind = 'global' and p_action = 'unlimited') then
        return 'bad';
    end if;

    if p_action = 'deny' then
        update public.limit_requests set status = 'denied', decided_at = now()
        where kind = p_kind and coalesce(session_id, '') = coalesce(p_session, '') and day = p_day and status = 'pending';
        if not found then  -- said no before being asked: no request today either
            insert into public.limit_requests (kind, session_id, day, used, status, decided_at)
            values (p_kind, p_session, p_day, 0, 'denied', now());
        end if;
        return 'ok';
    end if;

    if p_kind = 'global' then
        insert into public.chat_usage_daily (day) values (p_day) on conflict (day) do nothing;
        update public.chat_usage_daily set extra = extra + p_amount where day = p_day;
    else
        perform public.desk_usage_row(p_session, p_day);
        if p_action = 'add' then
            update public.chat_usage set extra = extra + p_amount where session_id = p_session and day = p_day;
        else
            update public.chat_usage set unlimited = true where session_id = p_session and day = p_day;
        end if;
    end if;
    update public.limit_requests
        set status = case when p_action = 'unlimited' then 'today' else 'granted' end,
            amount = p_amount, decided_at = now()
    where kind = p_kind and coalesce(session_id, '') = coalesce(p_session, '') and day = p_day and status = 'pending';
    return 'ok';
end $$;

-- Everything a card shows, as JSON (the edge function renders it).
create or replace function public.desk_card(p_kind text, p_session text, p_day date) returns jsonb
language plpgsql stable security definer set search_path = public, pg_temp as $$
declare
    s public.chat_limit_settings%rowtype;
    u public.chat_usage%rowtype;
    g public.chat_usage_daily%rowtype;
begin
    select * into s from public.chat_limit_settings where id = 1;
    select * into g from public.chat_usage_daily where day = p_day;
    if p_kind = 'session' then
        select * into u from public.chat_usage where session_id = p_session and day = p_day;
    end if;
    return jsonb_build_object(
        'kind', p_kind, 'session_id', p_session, 'day', p_day, 'is_today', p_day = public.desk_today(),
        'visitor_no', u.visitor_no, 'used', coalesce(case when p_kind = 'session' then u.used else g.used end, 0),
        'allowed', case when p_kind = 'session' then
                        case when u.unlimited then null else s.per_session_daily + coalesce(u.extra, 0) end
                   else s.global_daily + coalesce(g.extra, 0) end,
        'recent', coalesce(u.recent, '[]'::jsonb),
        'request', public.desk_request_state(p_kind, p_session, p_day),
        'card_message_id', case when p_kind = 'session' then u.card_message_id else g.card_message_id end,
        'ping_message_id', case when p_kind = 'session' then u.ping_message_id else g.ping_message_id end,
        'month_used', public.desk_month_used(p_day), 'monthly_budget', s.monthly_budget);
end $$;

-- Only one call may post a new card: it marks the card 'posting:<time>' first. A mark older than
-- 60 seconds (a call that died) can be taken over.
create or replace function public.desk_claim_card(p_kind text, p_session text, p_day date) returns boolean
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    mark text := 'posting:' || extract(epoch from now())::bigint;
    stale bigint := extract(epoch from now())::bigint - 60;
begin
    if p_kind = 'session' then
        update public.chat_usage set card_message_id = mark
        where session_id = p_session and day = p_day
          and (card_message_id is null or (card_message_id like 'posting:%'
               and split_part(card_message_id, ':', 2)::bigint < stale));
    else
        insert into public.chat_usage_daily (day) values (p_day) on conflict (day) do nothing;
        update public.chat_usage_daily set card_message_id = mark
        where day = p_day
          and (card_message_id is null or (card_message_id like 'posting:%'
               and split_part(card_message_id, ':', 2)::bigint < stale));
    end if;
    return found;
end $$;

-- Remember which Discord messages show a card ('' clears). Not watched by the trigger.
create or replace function public.desk_set_messages(p_kind text, p_session text, p_day date, p_card text, p_ping text)
returns void language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
    if p_kind = 'session' then
        update public.chat_usage set card_message_id = coalesce(nullif(p_card, ''), card_message_id),
                                     ping_message_id = case when p_ping is null then ping_message_id else nullif(p_ping, '') end
        where session_id = p_session and day = p_day;
    else
        update public.chat_usage_daily set card_message_id = coalesce(nullif(p_card, ''), card_message_id),
                                           ping_message_id = case when p_ping is null then ping_message_id else nullif(p_ping, '') end
        where day = p_day;
    end if;
end $$;


-- ---------------------------------------------------------------------------------------------
-- The trigger: tell the edge function a card needs drawing (and whether to ping the owner)
-- ---------------------------------------------------------------------------------------------
create or replace function public.desk_notify() returns trigger
language plpgsql security definer set search_path = public, pg_temp as $$
declare
    c public.desk_config%rowtype;
    payload jsonb;
begin
    select * into c from public.desk_config where id = 1;
    if c.function_url is null or c.function_url = '' then return null; end if;
    if tg_table_name = 'chat_usage' then
        payload := jsonb_build_object('desk', 'session', 'session_id', new.session_id, 'day', new.day, 'ping', false);
    elsif tg_table_name = 'chat_usage_daily' then
        return null;  -- the site-wide card follows its request (below)
    else
        payload := jsonb_build_object('desk', new.kind, 'session_id', new.session_id, 'day', new.day,
                                      'ping', tg_op = 'INSERT' and new.status = 'pending');
    end if;
    perform net.http_post(
        url := c.function_url,
        body := payload,
        headers := jsonb_build_object('Content-Type', 'application/json', 'x-desk-secret', c.secret),
        timeout_milliseconds := 8000);
    return null;
end $$;

drop trigger if exists chat_usage_desk on public.chat_usage;
create trigger chat_usage_desk after insert or update of used, extra, unlimited on public.chat_usage
    for each row execute function public.desk_notify();
drop trigger if exists limit_requests_desk on public.limit_requests;
create trigger limit_requests_desk after insert or update of status on public.limit_requests
    for each row execute function public.desk_notify();


-- ---------------------------------------------------------------------------------------------
-- Who may call what
-- ---------------------------------------------------------------------------------------------
revoke all on function public.desk_today(), public.desk_month_used(date), public.desk_check(text, date),
    public.desk_request_state(text, text, date), public.desk_ask(text, text, date, int),
    public.desk_usage_row(text, date), public.desk_grant(text, text, date, text, int),
    public.desk_card(text, text, date), public.desk_set_messages(text, text, date, text, text),
    public.desk_claim_card(text, text, date)
    from public, anon, authenticated;
grant execute on function public.desk_grant(text, text, date, text, int), public.desk_card(text, text, date),
    public.desk_set_messages(text, text, date, text, text), public.desk_claim_card(text, text, date)
    to service_role;

revoke all on function public.use_chat_message(text, text), public.chat_status(text), public.request_more(text) from public;
grant execute on function public.use_chat_message(text, text), public.chat_status(text), public.request_more(text)
    to anon, authenticated, service_role;

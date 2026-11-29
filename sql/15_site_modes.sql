-- 15_site_modes.sql
-- Usage warnings and site modes (normal / low usage / off), confirmed by the owner 2026-11-29.
-- Needs sql/11 to sql/14. Safe to re-run.
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run.
--
--   * Warnings (pinged in #twin-review by the edge function, PC on or off): 20% left and used up,
--     for today's cap (all visitors) and for the monthly budget; Gemini out of quota (at most once
--     an hour); and a visitor leaving a message while the site isn't in normal mode (once per
--     visitor per day).
--   * Modes: normal = the AI answers. low = no AI: Gui's own notes as written, and every message
--     reaches Gui in #twin-live. off = no answers: a notice, and messages still reach Gui.
--     Nothing is counted in low or off mode (no AI cost).
--   * Automatic low mode when today's cap, the monthly budget or Gemini's quota runs out; it ends
--     by itself (midnight / the 1st of next month / after an hour for Gemini). The owner's own
--     choice (/bot site) is never overridden by the automatic one.

-- ---------------------------------------------------------------------------------------------
-- Columns, tables
-- ---------------------------------------------------------------------------------------------
alter table public.chat_limit_settings
    add column if not exists site_mode    text not null default 'normal',
    add column if not exists mode_set_by  text not null default 'owner',
    add column if not exists mode_until   timestamptz,
    add column if not exists mode_reason  text;
alter table public.chat_limit_settings drop constraint if exists chat_limit_settings_mode_check;
alter table public.chat_limit_settings add constraint chat_limit_settings_mode_check
    check (site_mode in ('normal', 'low', 'off') and mode_set_by in ('owner', 'auto'));

create table if not exists public.usage_alerts (
    id          bigint generated always as identity primary key,
    kind        text not null,      -- daily_80 | daily_100 | month_80 | month_100 | model_quota | relay
    period      text not null,      -- the day, month, hour or visitor it is about (one alert each)
    text        text not null,
    posted      text,               -- null = not in Discord yet; 'claim' = being posted; else message id
    created_at  timestamptz not null default now(),
    unique (kind, period)
);
alter table public.usage_alerts enable row level security;
revoke all on public.usage_alerts from anon, authenticated;


-- ---------------------------------------------------------------------------------------------
-- Helpers
-- ---------------------------------------------------------------------------------------------
create or replace function public.desk_tz_start(d date) returns timestamptz
language sql immutable as $$ select (d::timestamp at time zone 'Asia/Kuala_Lumpur') $$;

-- The mode now. An automatic mode that has run its time goes back to normal here.
create or replace function public.desk_mode() returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    s public.chat_limit_settings%rowtype;
begin
    select * into s from public.chat_limit_settings where id = 1;
    if s.mode_set_by = 'auto' and s.site_mode <> 'normal' and s.mode_until is not null and s.mode_until <= now() then
        update public.chat_limit_settings
        set site_mode = 'normal', mode_set_by = 'owner', mode_until = null, mode_reason = null where id = 1;
        return 'normal';
    end if;
    return coalesce(s.site_mode, 'normal');
end $$;

-- Record a warning once per (kind, period). Returns true if it is new.
create or replace function public.desk_alert(p_kind text, p_period text, p_text text) returns boolean
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
    insert into public.usage_alerts (kind, period, text) values (p_kind, p_period, left(p_text, 1800))
    on conflict (kind, period) do nothing;
    return found;
end $$;

-- Switch to low usage mode by itself, unless the owner chose a mode (low/off) themselves.
create or replace function public.desk_auto_low(p_reason text, p_until timestamptz) returns boolean
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
    update public.chat_limit_settings
    set site_mode = 'low', mode_set_by = 'auto', mode_until = p_until, mode_reason = p_reason
    where id = 1 and (site_mode = 'normal' or mode_set_by = 'auto');
    return found;
end $$;

-- After a counted message: 20% left / used up warnings, and automatic low mode when used up.
create or replace function public.desk_check_usage(d date) returns void
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    s      public.chat_limit_settings%rowtype;
    g      public.chat_usage_daily%rowtype;
    cap    int;
    month  int := public.desk_month_used(d);
    mkey   text := to_char(d, 'YYYY-MM');
    tomorrow timestamptz := public.desk_tz_start(d + 1);
    next_month timestamptz := public.desk_tz_start((date_trunc('month', d) + interval '1 month')::date);
    switched boolean;
begin
    select * into s from public.chat_limit_settings where id = 1;
    select * into g from public.chat_usage_daily where day = d;
    cap := s.global_daily + coalesce(g.extra, 0);
    if g.used >= cap then
        if public.desk_alert('daily_100', d::text, format(
            '🛑 **Today''s chat cap is used up** (%s of %s messages for all visitors). ', g.used, cap)) then
            switched := public.desk_auto_low('today''s cap is used up', tomorrow);
            update public.usage_alerts set text = text || case when switched
                then 'The site switched itself to **low usage mode** (no AI: your notes as written, and visitors'' messages reach you in #twin-live) until midnight. `/bot site normal` switches back (then allow more on the 🚦 card).'
                else 'The site stays in the mode you chose.' end
            where kind = 'daily_100' and period = d::text;
        end if;
    elsif g.used >= ceil(cap * 0.8) then
        perform public.desk_alert('daily_80', d::text, format(
            '⚠️ **20%% of today''s chat cap is left**: %s of %s messages used by all visitors. Check usage with `/bot site`; `!limits daily <number>` changes the cap.', g.used, cap));
    end if;
    if month >= s.monthly_budget then
        if public.desk_alert('month_100', mkey, format(
            '🛑 **This month''s budget is used up** (%s of %s messages). ', month, s.monthly_budget)) then
            switched := public.desk_auto_low('this month''s budget is used up', next_month);
            update public.usage_alerts set text = text || case when switched
                then 'The site switched itself to **low usage mode** until the 1st of next month. `/bot site normal` switches back, but no AI answers are possible until the budget is raised (`!limits month <number>`).'
                else 'The site stays in the mode you chose.' end
            where kind = 'month_100' and period = mkey;
        end if;
    elsif month >= ceil(s.monthly_budget * 0.8) then
        perform public.desk_alert('month_80', mkey, format(
            '⚠️ **20%% of this month''s budget is left**: %s of %s messages used. Check usage with `/bot site`; `!limits month <number>` changes the budget.', month, s.monthly_budget));
    end if;
end $$;


-- ---------------------------------------------------------------------------------------------
-- The site's calls (public key)
-- ---------------------------------------------------------------------------------------------
-- Count one visitor message. New statuses: low_mode / off (nothing counted, no AI) and, as
-- before, taken_over / ok / session_limit / global_limit / monthly_budget.
create or replace function public.use_chat_message(p_session text, p_question text default null)
returns table (status text, request text, used int, allowed int)
language plpgsql volatile security definer set search_path = public, pg_temp as $$
#variable_conflict use_column
declare
    d    date := public.desk_today();
    st   text;
    md   text;
    u    public.chat_usage%rowtype;
    g    public.chat_usage_daily%rowtype;
    req  text := 'none';
    q    text := left(regexp_replace(coalesce(p_question, ''), '\s+', ' ', 'g'), 200);
    lim  int;
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    insert into public.chat_usage_daily (day) values (d) on conflict (day) do nothing;
    select * into g from public.chat_usage_daily where day = d for update;
    perform public.desk_usage_row(p_session, d);
    perform public.live_expire_takeover(p_session, d);
    select * into u from public.chat_usage where session_id = p_session and day = d for update;
    select per_session_daily into lim from public.chat_limit_settings where id = 1;
    lim := case when u.unlimited then null else lim + u.extra end;

    if u.taken_over then
        return query select 'taken_over'::text, 'none'::text, u.used, lim; return;
    end if;
    md := public.desk_mode();
    if md <> 'normal' then
        return query select (case when md = 'off' then 'off' else 'low_mode' end)::text, 'none'::text, u.used, lim;
        return;
    end if;

    select c.status into st from public.desk_check(p_session, d) c;
    if st = 'global_limit' then
        req := public.desk_ask('global', null, d, g.used);
    elsif st = 'session_limit' then
        req := public.desk_ask('session', p_session, d, u.used);
    end if;
    if st <> 'ok' then
        return query select st, req, u.used, lim; return;
    end if;

    update public.chat_usage set
        used = chat_usage.used + 1,
        recent = case when q = '' then chat_usage.recent else coalesce((
            select jsonb_agg(x.e order by x.n) from jsonb_array_elements(
                jsonb_build_array(to_jsonb(q)) || chat_usage.recent) with ordinality as x(e, n)
            where x.n <= 5), '[]'::jsonb) end
    where session_id = p_session and day = d;
    update public.chat_usage_daily set used = chat_usage_daily.used + 1 where day = d;
    perform public.desk_check_usage(d);
    return query select 'ok'::text, public.desk_request_state('session', p_session, d), u.used + 1, lim;
end $$;

-- "N left", now with the site's mode (the return columns changed, so it is dropped first).
drop function if exists public.chat_status(text);
create or replace function public.chat_status(p_session text)
returns table (status text, request text, used int, allowed int, owner_online boolean, mode text)
language plpgsql volatile security definer set search_path = public, pg_temp as $$
#variable_conflict use_column
declare
    d date := public.desk_today();
    c record;
    online boolean;
    md text := public.desk_mode();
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
        c.used, case when c.unlimited then null else c.allowed end, coalesce(online, false), md;
end $$;

-- Log one turn (sql/14), and also messages sent while the site is in low or off mode: those reach
-- the owner (at most 60 lines per visitor per day), with one ping per visitor per day.
create or replace function public.chat_reply(p_session text, p_question text, p_answer text default null)
returns boolean
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    d     date := public.desk_today();
    u     public.chat_usage%rowtype;
    bots  int;
    lines int;
    md    text := public.desk_mode();
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    select * into u from public.chat_usage where session_id = p_session and day = d for update;
    if not found or coalesce(btrim(p_question), '') = '' then return false; end if;
    select count(*) into bots from public.chat_messages m
    where m.session_id = p_session and m.day = d and m.role = 'bot';
    if p_answer is not null and bots < u.used then
        null;  -- a counted message and its AI answer: logged as usual, even if that message just
               -- used up a limit and switched the site to low mode
    elsif md <> 'normal' and not u.taken_over then
        select count(*) into lines from public.chat_messages m where m.session_id = p_session and m.day = d;
        if lines >= 60 then return false; end if;
        perform public.desk_alert('relay', p_session || ':' || d::text, format(
            '📨 **Visitor %s left a message** while the site is in %s mode. Read it and reply in #twin-live (thread "Visitor %s · %s").',
            coalesce(u.visitor_no::text, '?'), case when md = 'off' then 'off' else 'low usage' end,
            coalesce(u.visitor_no::text, '?'), d));
    elsif p_answer is null then
        if not u.taken_over then return false; end if;
    else
        return false;  -- an AI answer for a message that was never counted: no padding
    end if;
    insert into public.chat_messages (session_id, day, role, text) values (p_session, d, 'visitor', left(p_question, 500));
    if p_answer is not null and btrim(p_answer) <> '' then
        insert into public.chat_messages (session_id, day, role, text) values (p_session, d, 'bot', left(p_answer, 2000));
    end if;
    return true;
end $$;

-- The site saw Gemini refuse for quota (HTTP 429): warn once an hour and go to low mode for an hour.
create or replace function public.report_model_problem(p_kind text) returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    hour_key text := to_char(now() at time zone 'Asia/Kuala_Lumpur', 'YYYY-MM-DD HH24');
    switched boolean;
begin
    if p_kind <> 'quota' then return public.desk_mode(); end if;
    if public.desk_alert('model_quota', hour_key,
        '🛑 **Gemini is out of quota** (HTTP 429), so visitors can''t get AI answers. ') then
        switched := public.desk_auto_low('Gemini is out of quota', now() + interval '1 hour');
        update public.usage_alerts set text = text || case when switched
            then 'The site switched itself to **low usage mode** for an hour (your notes as written; visitors'' messages reach you in #twin-live). Gemini''s free quota resets at 4 PM Malaysia time.'
            else 'The site stays in the mode you chose.' end
        where kind = 'model_quota' and period = hour_key;
    end if;
    return public.desk_mode();
end $$;


-- ---------------------------------------------------------------------------------------------
-- The owner's side (service key: the edge function's /bot site, and alerts)
-- ---------------------------------------------------------------------------------------------
create or replace function public.desk_usage_summary() returns jsonb
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    d date := public.desk_today();
    md text := public.desk_mode();
    s public.chat_limit_settings%rowtype;
    g public.chat_usage_daily%rowtype;
begin
    select * into s from public.chat_limit_settings where id = 1;
    select * into g from public.chat_usage_daily where day = d;
    return jsonb_build_object(
        'mode', md, 'set_by', s.mode_set_by, 'until', s.mode_until, 'reason', s.mode_reason,
        'today_used', coalesce(g.used, 0), 'today_cap', s.global_daily + coalesce(g.extra, 0),
        'month_used', public.desk_month_used(d), 'month_budget', s.monthly_budget,
        'per_visitor', s.per_session_daily,
        'visitors_today', (select count(*) from public.chat_usage c where c.day = d),
        'open_requests', (select count(*) from public.limit_requests r where r.status = 'pending' and r.day = d));
end $$;

create or replace function public.desk_set_mode(p_mode text) returns jsonb
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
    if p_mode not in ('normal', 'low', 'off') then raise exception 'unknown mode'; end if;
    update public.chat_limit_settings
    set site_mode = p_mode, mode_set_by = 'owner', mode_until = null,
        mode_reason = case when p_mode = 'normal' then null else 'set by Gui' end
    where id = 1;
    return public.desk_usage_summary();
end $$;

-- Claim a warning for posting (once), then record the Discord message.
create or replace function public.desk_alert_claim(p_id bigint) returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    t text;
begin
    update public.usage_alerts set posted = 'claim' where id = p_id and posted is null returning text into t;
    return t;
end $$;

create or replace function public.desk_alert_posted(p_id bigint, p_message text) returns void
language sql volatile security definer set search_path = public, pg_temp as $$
    update public.usage_alerts set posted = coalesce(nullif(p_message, ''), 'failed') where id = p_id
$$;

create or replace function public.alert_notify() returns trigger
language plpgsql security definer set search_path = public, pg_temp as $$
declare
    c public.desk_config%rowtype;
begin
    select * into c from public.desk_config where id = 1;
    if c.function_url is null or c.function_url = '' then return null; end if;
    perform net.http_post(
        url := c.function_url,
        body := jsonb_build_object('desk', 'alert', 'id', new.id),
        headers := jsonb_build_object('Content-Type', 'application/json', 'x-desk-secret', c.secret),
        timeout_milliseconds := 8000);
    return null;
end $$;

-- pg_net sends its requests only after the transaction commits, and the edge function reads the
-- alert's text when it posts (desk_alert_claim), so the "used up" texts, finished by an update in
-- the same transaction, are always posted complete.
drop trigger if exists usage_alerts_post on public.usage_alerts;
create trigger usage_alerts_post after insert on public.usage_alerts
    for each row execute function public.alert_notify();


-- ---------------------------------------------------------------------------------------------
-- Who may call what
-- ---------------------------------------------------------------------------------------------
revoke all on function public.desk_mode(), public.desk_alert(text, text, text), public.desk_auto_low(text, timestamptz),
    public.desk_check_usage(date), public.desk_usage_summary(), public.desk_set_mode(text),
    public.desk_alert_claim(bigint), public.desk_alert_posted(bigint, text)
    from public, anon, authenticated;
grant execute on function public.desk_usage_summary(), public.desk_set_mode(text), public.desk_alert_claim(bigint),
    public.desk_alert_posted(bigint, text) to service_role;

revoke all on function public.use_chat_message(text, text), public.chat_status(text), public.chat_reply(text, text, text),
    public.report_model_problem(text) from public;
grant execute on function public.use_chat_message(text, text), public.chat_status(text), public.chat_reply(text, text, text),
    public.report_model_problem(text) to anon, authenticated, service_role;

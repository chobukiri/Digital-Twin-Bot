-- 21_close_cards.sql
-- Visitor cards in #twin-review close by themselves and can be ignored (owner request 2026-11-30).
-- Needs sql/12-17. Safe to re-run.
--
-- Run this FIRST, then redeploy the edge function (paste supabase/dashboard/power-switch.ts, Deploy).
--
--   * Chat ended (sql/16): the card is redrawn as one line without the +10 / +25 / ... buttons, unless
--     the visitor is waiting for an answer. It opens again if they write again that day.
--   * Day over: desk_close_old() (every 10 minutes, works with the PC off) expires unanswered requests
--     and has each old card redrawn as closed. Before, nothing redrew a card after midnight.
--   * Ignore: desk_dismiss() hides the card; only a new request from that visitor brings it back.

alter table public.chat_usage
    add column if not exists card_hidden boolean not null default false,
    add column if not exists card_closed boolean not null default false;
alter table public.chat_usage_daily
    add column if not exists card_hidden boolean not null default false,
    add column if not exists card_closed boolean not null default false;

-- As sql/12, plus 'ended' and 'hidden'.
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
        'ended', p_kind = 'session' and coalesce(u.chat_state = 'ended', false),
        'hidden', coalesce(case when p_kind = 'session' then u.card_hidden else g.card_hidden end, false),
        'card_message_id', case when p_kind = 'session' then u.card_message_id else g.card_message_id end,
        'ping_message_id', case when p_kind = 'session' then u.ping_message_id else g.ping_message_id end,
        'month_used', public.desk_month_used(p_day), 'monthly_budget', s.monthly_budget);
end $$;

-- Ignore / Remove. Returns the Discord messages to delete, and forgets them.
create or replace function public.desk_dismiss(p_kind text, p_session text, p_day date) returns jsonb
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    c text;
    p text;
begin
    if p_kind = 'session' then
        select card_message_id, ping_message_id into c, p from public.chat_usage
        where session_id = p_session and day = p_day for update;
        update public.chat_usage set card_hidden = true, card_message_id = null, ping_message_id = null
        where session_id = p_session and day = p_day;
    else
        select card_message_id, ping_message_id into c, p from public.chat_usage_daily where day = p_day for update;
        update public.chat_usage_daily set card_hidden = true, card_message_id = null, ping_message_id = null
        where day = p_day;
    end if;
    return jsonb_build_object('card', c, 'ping', p);
end $$;

-- A new request shows an ignored card again.
create or replace function public.desk_unhide(p_kind text, p_session text, p_day date) returns void
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
    if p_kind = 'session' then
        update public.chat_usage set card_hidden = false where session_id = p_session and day = p_day;
    else
        update public.chat_usage_daily set card_hidden = false where day = p_day;
    end if;
end $$;

-- The edge function has drawn a past day's card as closed: don't ask again.
create or replace function public.desk_card_closed(p_kind text, p_session text, p_day date) returns void
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
    if p_kind = 'session' then
        update public.chat_usage set card_closed = true where session_id = p_session and day = p_day;
    else
        update public.chat_usage_daily set card_closed = true where day = p_day;
    end if;
end $$;

-- Close the cards of days that are over. A card is asked for again until it is drawn (two weeks back).
create or replace function public.desk_close_old() returns int
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    c public.desk_config%rowtype;
    r record;
    n int := 0;
begin
    select * into c from public.desk_config where id = 1;
    if c.function_url is null or c.function_url = '' then return 0; end if;
    update public.limit_requests set status = 'expired', decided_at = now()
    where status = 'pending' and day < public.desk_today();
    for r in
        select * from (
            select 'session' as kind, cu.session_id, cu.day from public.chat_usage cu
            where cu.card_message_id is not null and cu.card_message_id not like 'posting:%' and not cu.card_closed
              and cu.day < public.desk_today() and cu.day >= public.desk_today() - 14
            union all
            select 'global', null, cd.day from public.chat_usage_daily cd
            where cd.card_message_id is not null and cd.card_message_id not like 'posting:%' and not cd.card_closed
              and cd.day < public.desk_today() and cd.day >= public.desk_today() - 14
        ) x order by x.day limit 20
    loop
        perform net.http_post(
            url := c.function_url,
            body := jsonb_build_object('desk', r.kind, 'session_id', r.session_id, 'day', r.day, 'ping', false),
            headers := jsonb_build_object('Content-Type', 'application/json', 'x-desk-secret', c.secret),
            timeout_milliseconds := 8000);
        n := n + 1;
    end loop;
    return n;
end $$;

-- The card follows the chat's open / ended state too.
drop trigger if exists chat_usage_desk on public.chat_usage;
create trigger chat_usage_desk after insert or update of used, extra, unlimited, chat_state on public.chat_usage
    for each row execute function public.desk_notify();

create extension if not exists pg_cron;
select cron.schedule('desk-close-old', '*/10 * * * *', 'select public.desk_close_old()');

revoke all on function public.desk_card(text, text, date), public.desk_dismiss(text, text, date),
    public.desk_unhide(text, text, date), public.desk_card_closed(text, text, date), public.desk_close_old()
    from public, anon, authenticated;
grant execute on function public.desk_card(text, text, date), public.desk_dismiss(text, text, date),
    public.desk_unhide(text, text, date), public.desk_card_closed(text, text, date), public.desk_close_old()
    to service_role;

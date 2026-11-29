-- 19_chat_with_gui.sql
-- "Chat with Gui": while the owner is online, a visitor can ask to chat. The owner gets a ping in
-- #twin-live with Accept / Not now buttons (decided 2026-11-29). Needs sql/12, sql/14, sql/16, sql/17.
-- Safe to re-run.
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run. Then redeploy the edge
-- function (python tools/build_power_switch.py, paste supabase/dashboard/power-switch.ts, Deploy).
--
--   * call_gui(session): the site's button. Only works while the PC bot saw the owner online in the
--     last 90 seconds. One request per 10 minutes and 5 per day per visitor, so the owner's phone
--     isn't spammed. Returns sent | pending | wait | limit | chatting | offline.
--   * The request's state is on the visitor's row (call_state: pending | accepted | declined).
--   * A trigger tells the edge function, which posts the ping (the only message that mentions the
--     owner; the visitor's words in it are inert).
--   * call_answer(...) (service key only): Accept = Take over (sql/14, the bot stops answering that
--     visitor); Not now = the visitor is told Gui can't chat right now.

alter table public.chat_usage
    add column if not exists call_state  text,
    add column if not exists call_at     timestamptz,
    add column if not exists call_count  int not null default 0;
alter table public.chat_usage drop constraint if exists chat_usage_call_state_check;
alter table public.chat_usage add constraint chat_usage_call_state_check
    check (call_state is null or call_state in ('pending', 'accepted', 'declined'));


-- ---------------------------------------------------------------------------------------------
-- The site's button (public key)
-- ---------------------------------------------------------------------------------------------
create or replace function public.call_gui(p_session text) returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    d date := public.desk_today();
    online boolean;
    u public.chat_usage%rowtype;
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    select coalesce(b.owner_presence = 'online' and b.owner_presence_at > now() - interval '90 seconds', false)
        into online from public.bot_status b where b.id = 1;
    if not coalesce(online, false) then return 'offline'; end if;

    perform public.desk_usage_row(p_session, d);
    perform public.live_expire_takeover(p_session, d);
    select * into u from public.chat_usage where session_id = p_session and day = d for update;
    if u.taken_over then return 'chatting'; end if;
    if u.call_at is not null and u.call_at > now() - interval '10 minutes' then
        return case when u.call_state = 'pending' then 'pending' else 'wait' end;
    end if;
    if u.call_count >= 5 then return 'limit'; end if;

    perform public.live_reopen(p_session, d);  -- an ended chat is open again
    update public.chat_usage set call_state = 'pending', call_at = now(), call_count = call_count + 1
    where session_id = p_session and day = d;
    insert into public.chat_messages (session_id, day, role, text)
    values (p_session, d, 'system', 'You asked to chat with Gui. Waiting for an answer…');
    return 'sent';
end $$;


-- ---------------------------------------------------------------------------------------------
-- The owner's side (service key: the edge function)
-- ---------------------------------------------------------------------------------------------
-- p_action: accept | decline. Returns ok | already (not pending any more) | expired | bad.
create or replace function public.call_answer(p_session text, p_day date, p_action text) returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    st text;
begin
    if p_action not in ('accept', 'decline') then return 'bad'; end if;
    if p_day <> public.desk_today() then return 'expired'; end if;
    select call_state into st from public.chat_usage where session_id = p_session and day = p_day for update;
    if not found then return 'bad'; end if;
    if st is distinct from 'pending' then return 'already'; end if;
    if p_action = 'accept' then
        update public.chat_usage set call_state = 'accepted' where session_id = p_session and day = p_day;
        perform public.live_owner(p_session, p_day, 'take', null);
    else
        update public.chat_usage set call_state = 'declined' where session_id = p_session and day = p_day;
        insert into public.chat_messages (session_id, day, role, text)
        values (p_session, p_day, 'system', 'Gui can''t chat right now. The assistant is still here to help.');
    end if;
    return 'ok';
end $$;

-- What the ping needs: the visitor's number and latest question.
create or replace function public.call_info(p_session text, p_day date) returns jsonb
language sql stable security definer set search_path = public, pg_temp as $$
    select jsonb_build_object('session_id', cu.session_id, 'day', cu.day, 'visitor_no', cu.visitor_no,
        'last_question', cu.recent ->> 0, 'call_state', cu.call_state, 'is_today', cu.day = public.desk_today(),
        'live_channel_id', (select live_channel_id from public.desk_config where id = 1))
    from public.chat_usage cu where cu.session_id = p_session and cu.day = p_day
$$;


-- ---------------------------------------------------------------------------------------------
-- Trigger: a new request -> the edge function posts the ping (same secret as sql/12)
-- ---------------------------------------------------------------------------------------------
create or replace function public.call_notify() returns trigger
language plpgsql security definer set search_path = public, pg_temp as $$
declare
    c public.desk_config%rowtype;
begin
    select * into c from public.desk_config where id = 1;
    if c.function_url is null or c.function_url = '' or c.live_channel_id is null or c.live_channel_id = '' then
        return null;
    end if;
    perform net.http_post(
        url := c.function_url,
        body := jsonb_build_object('desk', 'call', 'session_id', new.session_id, 'day', new.day),
        headers := jsonb_build_object('Content-Type', 'application/json', 'x-desk-secret', c.secret),
        timeout_milliseconds := 8000);
    return null;
end $$;

drop trigger if exists chat_usage_call on public.chat_usage;
create trigger chat_usage_call after update of call_at on public.chat_usage
    for each row when (new.call_state = 'pending') execute function public.call_notify();


-- ---------------------------------------------------------------------------------------------
-- Who may call what
-- ---------------------------------------------------------------------------------------------
revoke all on function public.call_gui(text), public.call_answer(text, date, text),
    public.call_info(text, date), public.call_notify() from public, anon, authenticated;
grant execute on function public.call_gui(text) to anon, authenticated, service_role;
grant execute on function public.call_answer(text, date, text), public.call_info(text, date) to service_role;

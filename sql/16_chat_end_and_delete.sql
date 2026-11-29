-- 16_chat_end_and_delete.sql
-- Live chats end and are kept; the owner can type replies in the thread and delete a chat
-- (confirmed by the owner 2026-11-29). Needs sql/14 and sql/15. Safe to re-run.
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run.
-- It turns on pg_cron (Supabase: Database > Extensions also shows it) for the idle check.
--
--   * A chat ENDS after 20 minutes with no message from either side, or about 2 minutes after the
--     visitor's page stops checking in (tab closed). The thread gets a note only the owner sees
--     ("💤 ... everything is saved"), the header says "Chat ended", and a takeover ends too.
--     Nothing is deleted: the lines stay in chat_messages and in the Discord thread.
--   * If the visitor writes again the same day, the chat reopens ("▶️ The visitor is back").
--   * The owner can type a reply straight into the visitor's thread (read by the PC bot while it
--     runs): live_owner_typed() stores it as already posted, so it isn't repeated.
--   * Delete chat (two presses on the header): live_delete() removes the chat's lines; the edge
--     function deletes the thread and its header.

-- ---------------------------------------------------------------------------------------------
-- Columns
-- ---------------------------------------------------------------------------------------------
alter table public.chat_usage
    add column if not exists chat_state    text not null default 'open',
    add column if not exists ended_at      timestamptz,
    add column if not exists page_seen_at  timestamptz;
alter table public.chat_usage drop constraint if exists chat_usage_chat_state_check;
alter table public.chat_usage add constraint chat_usage_chat_state_check check (chat_state in ('open', 'ended'));

-- 'note' lines are for the owner's thread only (the visitor's page never gets them).
alter table public.chat_messages drop constraint if exists chat_messages_role_check;
alter table public.chat_messages add constraint chat_messages_role_check
    check (role in ('visitor', 'bot', 'owner', 'system', 'note'));


-- ---------------------------------------------------------------------------------------------
-- The 20-minute rule (replaces sql/14's "10 minutes without an owner reply")
-- ---------------------------------------------------------------------------------------------
create or replace function public.live_last_line(p_session text, d date) returns timestamptz
language sql stable security definer set search_path = public, pg_temp as $$
    select max(m.created_at) from public.chat_messages m
    where m.session_id = p_session and m.day = d and m.role in ('visitor', 'bot', 'owner')
$$;

-- A takeover ends after 20 minutes without a message from either side.
create or replace function public.live_expire_takeover(p_session text, d date) returns void
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    last timestamptz := public.live_last_line(p_session, d);
begin
    update public.chat_usage set taken_over = false
    where session_id = p_session and day = d and taken_over
      and greatest(coalesce(last, now() - interval '1 day'), coalesce(last_owner_at, now() - interval '1 day'))
          < now() - interval '20 minutes';
    if found then
        insert into public.chat_messages (session_id, day, role, text)
        values (p_session, d, 'system', 'Gui has left the chat. The assistant is answering again.');
    end if;
end $$;

-- Close chats that went quiet (20 minutes) or whose page stopped checking in (2 minutes).
-- Run by pg_cron every 2 minutes; safe to run any time.
create or replace function public.live_close_idle() returns int
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    r record;
    last timestamptz;
    left_page boolean;
    closed int := 0;
begin
    for r in select * from public.chat_usage
             where chat_state = 'open' and thread_id is not null and thread_id not like 'making:%'
               and day >= public.desk_today() - 1
    loop
        last := public.live_last_line(r.session_id, r.day);
        if last is null then continue; end if;
        left_page := r.page_seen_at is not null and r.page_seen_at < now() - interval '2 minutes'
                     and last < now() - interval '2 minutes';
        if last < now() - interval '20 minutes' or left_page then
            if r.taken_over then
                update public.chat_usage set taken_over = false where session_id = r.session_id and day = r.day;
            end if;
            update public.chat_usage set chat_state = 'ended', ended_at = now()
            where session_id = r.session_id and day = r.day;
            insert into public.chat_messages (session_id, day, role, text) values (r.session_id, r.day, 'note',
                case when left_page
                     then '👋 The visitor left the page (closed the tab), so this chat has ended. Everything is saved here; nothing is deleted unless you press Delete chat.'
                     else '💤 No messages for 20 minutes, so this chat has ended. Everything is saved here; nothing is deleted unless you press Delete chat.' end);
            closed := closed + 1;
        end if;
    end loop;
    return closed;
end $$;

-- An ended chat that gets a new message is open again.
create or replace function public.live_reopen(p_session text, d date) returns void
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
    update public.chat_usage set chat_state = 'open', ended_at = null
    where session_id = p_session and day = d and chat_state = 'ended';
    if found then
        insert into public.chat_messages (session_id, day, role, text)
        values (p_session, d, 'note', '▶️ The visitor is back, so this chat is open again.');
    end if;
end $$;

create or replace function public.live_reopen_on_line() returns trigger
language plpgsql security definer set search_path = public, pg_temp as $$
begin
    if new.role in ('visitor', 'owner') then
        perform public.live_reopen(new.session_id, new.day);
    end if;
    return null;
end $$;
drop trigger if exists chat_messages_reopen on public.chat_messages;
create trigger chat_messages_reopen after insert on public.chat_messages
    for each row execute function public.live_reopen_on_line();

-- The page's poll now also says "still here" (for the tab-closed check). Otherwise as sql/14.
create or replace function public.chat_updates(p_session text, p_after bigint default 0)
returns table (id bigint, role text, text text, taken_over boolean)
language plpgsql volatile security definer set search_path = public, pg_temp as $$
#variable_conflict use_column
declare
    d date := public.desk_today();
    t boolean;
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    update public.chat_usage set page_seen_at = now() where session_id = p_session and day = d;
    perform public.live_expire_takeover(p_session, d);
    select coalesce(cu.taken_over, false) into t from public.chat_usage cu where cu.session_id = p_session and cu.day = d;
    t := coalesce(t, false);
    return query
        select m.id, m.role, m.text, t from public.chat_messages m
        where m.session_id = p_session and m.day = d and m.id > coalesce(p_after, 0)
          and m.role in ('owner', 'system')
        order by m.id limit 20;
    if not found then
        return query select 0::bigint, ''::text, ''::text, t;
    end if;
end $$;


-- ---------------------------------------------------------------------------------------------
-- The owner's side (service key)
-- ---------------------------------------------------------------------------------------------
-- A reply the owner typed in the visitor's thread (the PC bot reads it): it takes over like a
-- Reply..., and is stored as already posted (p_message = the owner's own Discord message).
create or replace function public.live_owner_typed(p_thread text, p_text text, p_message text) returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    u public.chat_usage%rowtype;
begin
    select * into u from public.chat_usage where thread_id = p_thread for update;
    if not found then return 'no chat'; end if;
    if u.day <> public.desk_today() then return 'expired'; end if;
    if coalesce(btrim(p_text), '') = '' then return 'bad'; end if;
    if not u.taken_over then
        insert into public.chat_messages (session_id, day, role, text)
        values (u.session_id, u.day, 'system', 'Gui has joined the chat.');
    end if;
    update public.chat_usage set taken_over = true, last_owner_at = now()
    where session_id = u.session_id and day = u.day;
    insert into public.chat_messages (session_id, day, role, text, posted)
    values (u.session_id, u.day, 'owner', left(p_text, 1500), coalesce(nullif(p_message, ''), 'typed'));
    return 'ok';
end $$;

-- Delete one chat's lines (the counts and limits stay). Returns the thread id to remove in Discord.
create or replace function public.live_delete(p_session text, p_day date) returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    t text;
begin
    select thread_id into t from public.chat_usage where session_id = p_session and day = p_day for update;
    if not found then return null; end if;
    delete from public.chat_messages where session_id = p_session and day = p_day;
    update public.chat_usage set thread_id = null, taken_over = false, chat_state = 'ended', ended_at = coalesce(ended_at, now())
    where session_id = p_session and day = p_day;
    return coalesce(t, '');
end $$;

-- live_info now also reports whether the chat has ended.
create or replace function public.live_info(p_session text, p_day date) returns jsonb
language sql stable security definer set search_path = public, pg_temp as $$
    select jsonb_build_object('session_id', cu.session_id, 'day', cu.day, 'visitor_no', cu.visitor_no,
        'thread_id', cu.thread_id, 'taken_over', cu.taken_over, 'is_today', cu.day = public.desk_today(),
        'ended', cu.chat_state = 'ended',
        'live_channel_id', (select live_channel_id from public.desk_config where id = 1))
    from public.chat_usage cu where cu.session_id = p_session and cu.day = p_day
$$;

-- The header follows the takeover AND the ended state.
drop trigger if exists chat_usage_live on public.chat_usage;
create trigger chat_usage_live after update of taken_over, chat_state on public.chat_usage
    for each row execute function public.live_notify();


-- ---------------------------------------------------------------------------------------------
-- The idle check, every 2 minutes, on Supabase (works with the PC off)
-- ---------------------------------------------------------------------------------------------
create extension if not exists pg_cron;
select cron.schedule('live-close-idle', '*/2 * * * *', 'select public.live_close_idle()');


-- ---------------------------------------------------------------------------------------------
-- Who may call what
-- ---------------------------------------------------------------------------------------------
revoke all on function public.live_last_line(text, date), public.live_close_idle(), public.live_reopen(text, date),
    public.live_owner_typed(text, text, text), public.live_delete(text, date)
    from public, anon, authenticated;
grant execute on function public.live_owner_typed(text, text, text), public.live_delete(text, date),
    public.live_close_idle() to service_role;
revoke all on function public.chat_updates(text, bigint) from public;
grant execute on function public.chat_updates(text, bigint) to anon, authenticated, service_role;

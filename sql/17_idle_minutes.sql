-- 17_idle_minutes.sql
-- How many quiet minutes end a takeover and a live chat: a setting, 10 by default (the owner found
-- 20 too long, 2026-11-29). Change it with `!limits idle <minutes>` in #twin-console. Needs sql/16.
-- Safe to re-run.
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run.

alter table public.chat_limit_settings add column if not exists idle_minutes int not null default 10;
alter table public.chat_limit_settings drop constraint if exists chat_limit_settings_idle_check;
alter table public.chat_limit_settings add constraint chat_limit_settings_idle_check check (idle_minutes between 2 and 240);

create or replace function public.live_idle() returns interval
language sql stable security definer set search_path = public, pg_temp as $$
    select make_interval(mins => coalesce((select idle_minutes from public.chat_limit_settings where id = 1), 10))
$$;

-- A takeover ends after the idle time without a message from either side.
create or replace function public.live_expire_takeover(p_session text, d date) returns void
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    last timestamptz := public.live_last_line(p_session, d);
begin
    update public.chat_usage set taken_over = false
    where session_id = p_session and day = d and taken_over
      and greatest(coalesce(last, now() - interval '1 day'), coalesce(last_owner_at, now() - interval '1 day'))
          < now() - public.live_idle();
    if found then
        insert into public.chat_messages (session_id, day, role, text)
        values (p_session, d, 'system', 'Gui has left the chat. The assistant is answering again.');
    end if;
end $$;

-- Close chats that went quiet for the idle time, or whose page stopped checking in (2 minutes).
create or replace function public.live_close_idle() returns int
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    r record;
    last timestamptz;
    left_page boolean;
    closed int := 0;
    idle interval := public.live_idle();
begin
    for r in select * from public.chat_usage
             where chat_state = 'open' and thread_id is not null and thread_id not like 'making:%'
               and day >= public.desk_today() - 1
    loop
        last := public.live_last_line(r.session_id, r.day);
        if last is null then continue; end if;
        left_page := r.page_seen_at is not null and r.page_seen_at < now() - interval '2 minutes'
                     and last < now() - interval '2 minutes';
        if last < now() - idle or left_page then
            if r.taken_over then
                update public.chat_usage set taken_over = false where session_id = r.session_id and day = r.day;
            end if;
            update public.chat_usage set chat_state = 'ended', ended_at = now()
            where session_id = r.session_id and day = r.day;
            insert into public.chat_messages (session_id, day, role, text) values (r.session_id, r.day, 'note',
                case when left_page
                     then '👋 The visitor left the page (closed the tab), so this chat has ended. Everything is saved here; nothing is deleted unless you press Delete chat.'
                     else format('💤 No messages for %s minutes, so this chat has ended. Everything is saved here; nothing is deleted unless you press Delete chat.',
                                 extract(epoch from idle)::int / 60) end);
            closed := closed + 1;
        end if;
    end loop;
    return closed;
end $$;

-- The thread header shows the idle time.
create or replace function public.live_info(p_session text, p_day date) returns jsonb
language sql stable security definer set search_path = public, pg_temp as $$
    select jsonb_build_object('session_id', cu.session_id, 'day', cu.day, 'visitor_no', cu.visitor_no,
        'thread_id', cu.thread_id, 'taken_over', cu.taken_over, 'is_today', cu.day = public.desk_today(),
        'ended', cu.chat_state = 'ended',
        'idle_minutes', extract(epoch from public.live_idle())::int / 60,
        'live_channel_id', (select live_channel_id from public.desk_config where id = 1))
    from public.chat_usage cu where cu.session_id = p_session and cu.day = p_day
$$;

revoke all on function public.live_idle() from public, anon, authenticated;

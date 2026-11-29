-- 20_call_status.sql
-- What the site needs after a reload (owner feedback 2026-11-29): whether this visitor's "Chat with
-- Gui" request is still waiting, how long until they may ask again, how many requests are left
-- today, whether Gui is chatting with them, and the newest line id (so a reloaded page doesn't
-- replay old notes). Read-only. Needs sql/19. Safe to re-run.
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run.

create or replace function public.call_status(p_session text)
returns table (call_state text, wait_seconds int, calls_left int, taken_over boolean, last_line_id bigint)
language plpgsql stable security definer set search_path = public, pg_temp as $$
#variable_conflict use_column
declare
    d date := public.desk_today();
    u public.chat_usage%rowtype;
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    select * into u from public.chat_usage cu where cu.session_id = p_session and cu.day = d;
    return query select
        u.call_state,
        case when u.call_at is null then 0
             else greatest(0, ceil(extract(epoch from (u.call_at + interval '10 minutes' - now()))))::int end,
        greatest(0, 5 - coalesce(u.call_count, 0)),
        coalesce(u.taken_over, false),
        coalesce((select max(m.id) from public.chat_messages m
                  where m.session_id = p_session and m.day = d and m.role in ('owner', 'system')), 0);
end $$;

revoke all on function public.call_status(text) from public;
grant execute on function public.call_status(text) to anon, authenticated, service_role;

-- 13_desk_back_to_normal.sql
-- A visitor made "Unlimited today" can be put back on the normal limit (their card then shows the
-- +10 / +25 / +50 / Custom... buttons again). Needs sql/12. Safe to re-run.
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run.
-- Only desk_grant changes: it gains the action 'limit' (unlimited -> back to the daily limit,
-- keeping any +N already granted).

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
    if p_action not in ('add', 'unlimited', 'deny', 'limit')
       or (p_kind = 'global' and p_action in ('unlimited', 'limit')) then
        return 'bad';
    end if;

    if p_action = 'limit' then  -- back to the normal daily limit; no request is resolved by this
        update public.chat_usage set unlimited = false where session_id = p_session and day = p_day;
        return 'ok';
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

revoke all on function public.desk_grant(text, text, date, text, int) from public, anon, authenticated;
grant execute on function public.desk_grant(text, text, date, text, int) to service_role;

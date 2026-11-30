-- 23_jobs.sql
-- Job match (M3.2) and the job offers log (M3.3). Needs sql/22. Safe to re-run.
-- Run this FIRST, then redeploy the edge function (supabase/dashboard/power-switch.ts).
--
--   * Job match: a visitor pastes a job description, the site compares it with the public facts (one
--     longer AI call). 2 a day per visitor, each counts as 3 messages in the visitor's, the day's and
--     the month's limits. Only in normal mode, and not while Gui is answering the visitor. The text is
--     logged in the live chat like other messages.
--   * Job offers: a visitor sends Gui a job scope. No AI, so it works in every mode. 3 a day per visitor
--     and 20 a day in all (deleting one doesn't give it back). The table is private; a card that pings
--     the owner is posted in #twin-review by the edge function, PC on or off. Kept until the owner
--     deletes it, also after the chat is deleted or the day is over.

-- ---------------------------------------------------------------------------------------------
-- Tables and counters
-- ---------------------------------------------------------------------------------------------
alter table public.chat_usage
    add column if not exists job_matches        int not null default 0,
    add column if not exists job_matches_logged int not null default 0,
    add column if not exists job_offers         int not null default 0;
alter table public.chat_usage_daily
    add column if not exists job_offers         int not null default 0;

create table if not exists public.job_offers (
    id          bigint generated always as identity primary key,
    session_id  text not null,
    day         date not null,
    scope       text not null check (length(scope) between 1 and 4000),
    company     text check (length(company) <= 100),
    role        text check (length(role) <= 100),
    kind        text check (kind in ('internship', 'job')),
    contact     text check (length(contact) <= 200),
    status      text not null default 'new' check (status in ('new', 'interested', 'not_now')),
    message_id  text,   -- the card in #twin-review; 'posting:<epoch>' while it is being posted
    created_at  timestamptz not null default now()
);
alter table public.job_offers enable row level security;
revoke all on public.job_offers from anon, authenticated;


-- ---------------------------------------------------------------------------------------------
-- Job match (public key)
-- ---------------------------------------------------------------------------------------------
-- ok | taken_over | low_mode | off | match_limit | session_limit | global_limit | monthly_budget
create or replace function public.use_job_match(p_session text, p_text text default '')
returns table (status text, used int, allowed int)
language plpgsql volatile security definer set search_path = public, pg_temp as $$
#variable_conflict use_column
declare
    d    date := public.desk_today();
    cost constant int := 3;
    st   text;
    md   text;
    s    public.chat_limit_settings%rowtype;
    u    public.chat_usage%rowtype;
    g    public.chat_usage_daily%rowtype;
    lim  int;
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    -- The day's row is locked first, like use_chat_message, so everyone is counted one at a time.
    insert into public.chat_usage_daily (day) values (d) on conflict (day) do nothing;
    select * into g from public.chat_usage_daily where day = d for update;
    perform public.desk_usage_row(p_session, d);
    perform public.live_expire_takeover(p_session, d);
    select * into u from public.chat_usage where session_id = p_session and day = d for update;
    select * into s from public.chat_limit_settings where id = 1;
    lim := case when u.unlimited then null else s.per_session_daily + u.extra end;

    md := public.desk_mode();
    if u.taken_over then st := 'taken_over';
    elsif md <> 'normal' then st := case when md = 'off' then 'off' else 'low_mode' end;
    elsif u.job_matches >= 2 then st := 'match_limit';
    elsif public.desk_month_used(d) + cost > s.monthly_budget then st := 'monthly_budget';
    elsif g.used + cost > s.global_daily + g.extra then st := 'global_limit';
    elsif lim is not null and u.used + cost > lim then st := 'session_limit';
    else st := 'ok';
    end if;
    if st <> 'ok' then
        return query select st, u.used, lim; return;
    end if;

    update public.chat_usage set
        used = chat_usage.used + cost,
        job_matches = chat_usage.job_matches + 1,
        recent = coalesce((
            select jsonb_agg(x.e order by x.n) from jsonb_array_elements(
                jsonb_build_array(to_jsonb('📋 Job match: ' || left(regexp_replace(coalesce(p_text, ''), '\s+', ' ', 'g'), 150)))
                || chat_usage.recent) with ordinality as x(e, n)
            where x.n <= 5), '[]'::jsonb)
    where session_id = p_session and day = d;
    update public.chat_usage_daily set used = chat_usage_daily.used + cost where day = d;
    perform public.desk_check_usage(d);
    return query select 'ok'::text, u.used + cost, lim;
end $$;

-- Log one counted match in the live chat: the pasted text (in pieces, a line holds 2,000) and the result.
create or replace function public.job_match_log(p_session text, p_text text, p_answer text) returns boolean
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    d date := public.desk_today();
    t text := left(btrim(coalesce(p_text, '')), 4000);
    i int;
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    if t = '' then return false; end if;
    update public.chat_usage set job_matches_logged = job_matches_logged + 1
    where session_id = p_session and day = d and job_matches_logged < job_matches;
    if not found then return false; end if;  -- only a match that was counted is logged
    t := '📋 Job match: ' || t;
    for i in 0 .. (length(t) - 1) / 1800 loop
        if btrim(substr(t, i * 1800 + 1, 1800)) <> '' then
            insert into public.chat_messages (session_id, day, role, text)
            values (p_session, d, 'visitor', substr(t, i * 1800 + 1, 1800));
        end if;
    end loop;
    if btrim(coalesce(p_answer, '')) <> '' then
        insert into public.chat_messages (session_id, day, role, text) values (p_session, d, 'bot', left(p_answer, 1900));
    end if;
    return true;
end $$;


-- ---------------------------------------------------------------------------------------------
-- Job offers (public key): sent | limit (this visitor, 3) | full (everyone, 20) | empty
-- ---------------------------------------------------------------------------------------------
create or replace function public.send_job_offer(
    p_session text, p_scope text, p_company text default '', p_role text default '', p_kind text default '',
    p_contact text default '')
returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    d date := public.desk_today();
    g public.chat_usage_daily%rowtype;
    u public.chat_usage%rowtype;
    one constant text := '\s+';
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    if length(btrim(coalesce(p_scope, ''))) = 0 then return 'empty'; end if;
    insert into public.chat_usage_daily (day) values (d) on conflict (day) do nothing;
    select * into g from public.chat_usage_daily where day = d for update;
    if g.job_offers >= 20 then return 'full'; end if;
    perform public.desk_usage_row(p_session, d);
    select * into u from public.chat_usage where session_id = p_session and day = d for update;
    if u.job_offers >= 3 then return 'limit'; end if;

    insert into public.job_offers (session_id, day, scope, company, role, kind, contact) values (
        p_session, d, left(btrim(p_scope), 4000),
        nullif(left(btrim(regexp_replace(coalesce(p_company, ''), one, ' ', 'g')), 100), ''),
        nullif(left(btrim(regexp_replace(coalesce(p_role, ''), one, ' ', 'g')), 100), ''),
        case when p_kind in ('internship', 'job') then p_kind end,
        nullif(left(btrim(regexp_replace(coalesce(p_contact, ''), one, ' ', 'g')), 200), ''));
    update public.chat_usage set job_offers = chat_usage.job_offers + 1 where session_id = p_session and day = d;
    update public.chat_usage_daily set job_offers = chat_usage_daily.job_offers + 1 where day = d;
    -- A line in the visitor's #twin-live thread (made if needed), so the owner can reply there.
    perform public.live_reopen(p_session, d);
    insert into public.chat_messages (session_id, day, role, text)
    values (p_session, d, 'note', '📋 The visitor sent you a job scope: its card is in #twin-review.');
    return 'sent';
end $$;


-- ---------------------------------------------------------------------------------------------
-- The owner's side (service key: the edge function)
-- ---------------------------------------------------------------------------------------------
create or replace function public.job_info(p_id bigint) returns jsonb
language sql stable security definer set search_path = public, pg_temp as $$
    select to_jsonb(j) || jsonb_build_object(
        'visitor_no', (select v.no from public.visitors v where v.session_id = j.session_id),
        'name', (select v.name from public.visitors v where v.session_id = j.session_id))
    from public.job_offers j where j.id = p_id
$$;

-- Claim an offer's card for posting (once; a claim older than a minute was lost). Null = nothing to post.
create or replace function public.job_claim(p_id bigint) returns jsonb
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
    update public.job_offers set message_id = 'posting:' || extract(epoch from now())::bigint
    where id = p_id and (message_id is null or (message_id like 'posting:%'
          and split_part(message_id, ':', 2)::bigint < extract(epoch from now())::bigint - 60));
    if not found then return null; end if;
    return public.job_info(p_id);
end $$;

create or replace function public.job_posted(p_id bigint, p_message text) returns void
language sql volatile security definer set search_path = public, pg_temp as $$
    update public.job_offers set message_id = nullif(p_message, '') where id = p_id
$$;

create or replace function public.job_decide(p_id bigint, p_status text) returns jsonb
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
    if p_status not in ('interested', 'not_now') then raise exception 'unknown status'; end if;
    update public.job_offers set status = p_status where id = p_id;
    return public.job_info(p_id);
end $$;

-- Deleted for good (it may hold contact details). Returns the card's message id, or null if it was gone.
create or replace function public.job_delete(p_id bigint) returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    m text;
begin
    delete from public.job_offers where id = p_id returning coalesce(message_id, '') into m;
    return m;
end $$;

create or replace function public.job_notify() returns trigger
language plpgsql security definer set search_path = public, pg_temp as $$
declare
    c public.desk_config%rowtype;
begin
    select * into c from public.desk_config where id = 1;
    if c.function_url is null or c.function_url = '' then return null; end if;
    perform net.http_post(
        url := c.function_url,
        body := jsonb_build_object('desk', 'job', 'id', new.id),
        headers := jsonb_build_object('Content-Type', 'application/json', 'x-desk-secret', c.secret),
        timeout_milliseconds := 8000);
    return null;
end $$;
drop trigger if exists job_offers_post on public.job_offers;
create trigger job_offers_post after insert on public.job_offers
    for each row execute function public.job_notify();


-- ---------------------------------------------------------------------------------------------
-- Who may call what
-- ---------------------------------------------------------------------------------------------
revoke all on function public.use_job_match(text, text), public.job_match_log(text, text, text),
    public.send_job_offer(text, text, text, text, text, text), public.job_info(bigint), public.job_claim(bigint),
    public.job_posted(bigint, text), public.job_decide(bigint, text), public.job_delete(bigint), public.job_notify()
    from public, anon, authenticated;
grant execute on function public.use_job_match(text, text), public.job_match_log(text, text, text),
    public.send_job_offer(text, text, text, text, text, text) to anon, authenticated, service_role;
grant execute on function public.job_info(bigint), public.job_claim(bigint), public.job_posted(bigint, text),
    public.job_decide(bigint, text), public.job_delete(bigint) to service_role;

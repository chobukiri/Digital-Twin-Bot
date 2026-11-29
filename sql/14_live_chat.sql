-- 14_live_chat.sql
-- Watch visitors' chats live in #twin-live (a thread per visitor per day) and take over a chat
-- (confirmed by the owner 2026-11-29). Needs sql/12 and sql/13. Safe to re-run.
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run.
-- Then: create the #twin-live channel, give Twin Power access, run
-- `python tools/setup_visitor_desk.py --apply` (it fills desk_config.live_channel_id).
--
--   site  -> chat_reply(session, question, answer) logs a turn after use_chat_message counted it
--            (or, while the owner has taken over, logs the visitor's message only).
--            chat_updates(session, after_id) returns the owner's replies for the visitor's page
--            (polled every few seconds) and whether the owner has taken over.
--   DB    -> each new chat line calls the edge function (same trigger mechanism as sql/12),
--            which posts unposted lines into the visitor's thread, in order.
--   edge  -> thread buttons: Take over / Reply... / Hand back (live_owner()).
-- Takeover ends by itself after 10 minutes without an owner reply.

alter table public.desk_config add column if not exists live_channel_id text;
alter table public.chat_usage
    add column if not exists taken_over      boolean not null default false,
    add column if not exists last_owner_at   timestamptz,
    add column if not exists thread_id       text;

create table if not exists public.chat_messages (
    id          bigint generated always as identity primary key,
    session_id  text not null,
    day         date not null,
    role        text not null check (role in ('visitor', 'bot', 'owner', 'system')),
    text        text not null check (length(text) between 1 and 2000),
    posted      text,          -- null = not in Discord yet; 'claim:<epoch>' = being posted; else the message id
    created_at  timestamptz not null default now()
);
create index if not exists chat_messages_session_idx on public.chat_messages (session_id, day, id);
alter table public.chat_messages enable row level security;
revoke all on public.chat_messages from anon, authenticated;


-- Hand a chat back to the bot when the owner has been quiet for 10 minutes.
create or replace function public.live_expire_takeover(p_session text, d date) returns void
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
    update public.chat_usage set taken_over = false
    where session_id = p_session and day = d and taken_over
      and coalesce(last_owner_at, now() - interval '1 day') < now() - interval '10 minutes';
    if found then
        insert into public.chat_messages (session_id, day, role, text)
        values (p_session, d, 'system', 'Gui has left the chat. The assistant is answering again.');
    end if;
end $$;


-- ---------------------------------------------------------------------------------------------
-- The site (public key)
-- ---------------------------------------------------------------------------------------------
-- Count one visitor message, as before, but while the owner has taken over the chat nothing is
-- counted (no model call is made): status 'taken_over'.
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
    insert into public.chat_usage_daily (day) values (d) on conflict (day) do nothing;
    select * into g from public.chat_usage_daily where day = d for update;
    perform public.desk_usage_row(p_session, d);
    perform public.live_expire_takeover(p_session, d);
    select * into u from public.chat_usage where session_id = p_session and day = d for update;

    if u.taken_over then
        return query select 'taken_over'::text, 'none'::text, u.used, case when u.unlimited then null else
            (select per_session_daily from public.chat_limit_settings where id = 1) + u.extra end;
        return;
    end if;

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

-- Log one turn. With an answer: only for a message that was counted (one bot line per counted
-- message), so nobody can pad the transcript. Without an answer: only while taken over.
create or replace function public.chat_reply(p_session text, p_question text, p_answer text default null)
returns boolean
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    d     date := public.desk_today();
    u     public.chat_usage%rowtype;
    bots  int;
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    select * into u from public.chat_usage where session_id = p_session and day = d for update;
    if not found or coalesce(btrim(p_question), '') = '' then return false; end if;
    if p_answer is null then
        if not u.taken_over then return false; end if;
    else
        select count(*) into bots from public.chat_messages m
        where m.session_id = p_session and m.day = d and m.role = 'bot';
        if bots >= u.used then return false; end if;
    end if;
    insert into public.chat_messages (session_id, day, role, text) values (p_session, d, 'visitor', left(p_question, 500));
    if p_answer is not null and btrim(p_answer) <> '' then
        insert into public.chat_messages (session_id, day, role, text) values (p_session, d, 'bot', left(p_answer, 2000));
    end if;
    return true;
end $$;

-- The owner's replies (and joined/left notes) newer than p_after, plus the takeover state.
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
    perform public.live_expire_takeover(p_session, d);
    select coalesce(cu.taken_over, false) into t from public.chat_usage cu where cu.session_id = p_session and cu.day = d;
    t := coalesce(t, false);
    return query
        select m.id, m.role, m.text, t from public.chat_messages m
        where m.session_id = p_session and m.day = d and m.id > coalesce(p_after, 0)
          and m.role in ('owner', 'system')
        order by m.id limit 20;
    if not found then
        return query select 0::bigint, ''::text, ''::text, t;  -- no new lines, but the state
    end if;
end $$;


-- ---------------------------------------------------------------------------------------------
-- The owner's side (service key: the edge function)
-- ---------------------------------------------------------------------------------------------
-- p_action: take | back | reply (p_text). Reply also takes over. Returns ok | bad | expired.
create or replace function public.live_owner(p_session text, p_day date, p_action text, p_text text default null)
returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    was boolean;
begin
    if p_day <> public.desk_today() then return 'expired'; end if;
    select taken_over into was from public.chat_usage where session_id = p_session and day = p_day for update;
    if not found then return 'bad'; end if;
    if p_action = 'back' then
        if was then
            update public.chat_usage set taken_over = false where session_id = p_session and day = p_day;
            insert into public.chat_messages (session_id, day, role, text)
            values (p_session, p_day, 'system', 'Gui has left the chat. The assistant is answering again.');
        end if;
        return 'ok';
    end if;
    if p_action not in ('take', 'reply') then return 'bad'; end if;
    if p_action = 'reply' and coalesce(btrim(p_text), '') = '' then return 'bad'; end if;
    if not was then
        insert into public.chat_messages (session_id, day, role, text)
        values (p_session, p_day, 'system', 'Gui has joined the chat.');
    end if;
    update public.chat_usage set taken_over = true, last_owner_at = now() where session_id = p_session and day = p_day;
    if p_action = 'reply' then
        insert into public.chat_messages (session_id, day, role, text) values (p_session, p_day, 'owner', left(p_text, 1500));
    end if;
    return 'ok';
end $$;

-- Claim this visitor's unposted lines for posting, oldest first. Only one poster at a time per
-- visitor (a claim older than 60 s is taken over), so the thread keeps the order.
create or replace function public.live_claim(p_session text, p_day date)
returns table (id bigint, role text, text text)
language plpgsql volatile security definer set search_path = public, pg_temp as $$
#variable_conflict use_column
declare
    mark text := 'claim:' || extract(epoch from now())::bigint;
    stale bigint := extract(epoch from now())::bigint - 60;
begin
    perform 1 from public.chat_usage where session_id = p_session and day = p_day for update;
    if exists (select 1 from public.chat_messages m where m.session_id = p_session and m.day = p_day
               and m.posted like 'claim:%' and split_part(m.posted, ':', 2)::bigint >= stale) then
        return;  -- someone else is posting; they pick up these lines afterwards
    end if;
    return query
        with claimed as (
            update public.chat_messages m set posted = mark
            where m.session_id = p_session and m.day = p_day
              and (m.posted is null or (m.posted like 'claim:%' and split_part(m.posted, ':', 2)::bigint < stale))
            returning m.id, m.role, m.text
        )
        select c.id, c.role, c.text from claimed c order by c.id;
end $$;

create or replace function public.live_posted(p_ids bigint[], p_message text) returns void
language sql volatile security definer set search_path = public, pg_temp as $$
    update public.chat_messages set posted = coalesce(nullif(p_message, ''), 'posted') where id = any(p_ids)
$$;

-- Everything the thread needs: its id, the visitor number, the takeover state.
create or replace function public.live_info(p_session text, p_day date) returns jsonb
language sql stable security definer set search_path = public, pg_temp as $$
    select jsonb_build_object('session_id', cu.session_id, 'day', cu.day, 'visitor_no', cu.visitor_no,
        'thread_id', cu.thread_id, 'taken_over', cu.taken_over, 'is_today', cu.day = public.desk_today(),
        'live_channel_id', (select live_channel_id from public.desk_config where id = 1))
    from public.chat_usage cu where cu.session_id = p_session and cu.day = p_day
$$;

-- Only one call may create a visitor's thread ('making:<time>' first; stale after 60 s).
create or replace function public.live_claim_thread(p_session text, p_day date) returns boolean
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
    update public.chat_usage set thread_id = 'making:' || extract(epoch from now())::bigint
    where session_id = p_session and day = p_day
      and (thread_id is null or (thread_id like 'making:%'
           and split_part(thread_id, ':', 2)::bigint < extract(epoch from now())::bigint - 60));
    return found;
end $$;

create or replace function public.live_set_thread(p_session text, p_day date, p_thread text) returns void
language sql volatile security definer set search_path = public, pg_temp as $$
    update public.chat_usage set thread_id = nullif(p_thread, '') where session_id = p_session and day = p_day
$$;


-- ---------------------------------------------------------------------------------------------
-- Trigger: a new chat line -> the edge function posts it (same secret as sql/12)
-- ---------------------------------------------------------------------------------------------
create or replace function public.live_notify() returns trigger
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
        body := jsonb_build_object('desk', 'live', 'session_id', new.session_id, 'day', new.day),
        headers := jsonb_build_object('Content-Type', 'application/json', 'x-desk-secret', c.secret),
        timeout_milliseconds := 8000);
    return null;
end $$;

drop trigger if exists chat_messages_live on public.chat_messages;
create trigger chat_messages_live after insert on public.chat_messages
    for each row execute function public.live_notify();

-- The takeover state changes the thread's buttons: redraw the thread header too.
drop trigger if exists chat_usage_live on public.chat_usage;
create trigger chat_usage_live after update of taken_over on public.chat_usage
    for each row execute function public.live_notify();


-- ---------------------------------------------------------------------------------------------
-- Who may call what
-- ---------------------------------------------------------------------------------------------
revoke all on function public.live_expire_takeover(text, date), public.live_owner(text, date, text, text),
    public.live_claim(text, date), public.live_posted(bigint[], text), public.live_info(text, date),
    public.live_claim_thread(text, date), public.live_set_thread(text, date, text)
    from public, anon, authenticated;
grant execute on function public.live_owner(text, date, text, text), public.live_claim(text, date),
    public.live_posted(bigint[], text), public.live_info(text, date), public.live_claim_thread(text, date),
    public.live_set_thread(text, date, text) to service_role;

revoke all on function public.use_chat_message(text, text), public.chat_reply(text, text, text),
    public.chat_updates(text, bigint) from public;
grant execute on function public.use_chat_message(text, text), public.chat_reply(text, text, text),
    public.chat_updates(text, bigint) to anon, authenticated, service_role;

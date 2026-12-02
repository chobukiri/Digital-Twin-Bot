-- 26_feedback.sql
-- Feedback about the bot: a visitor reports a problem with the chat or suggests an idea to make it
-- better. Needs sql/23 (the same pattern as job scopes). Safe to re-run.
-- Run this FIRST, then redeploy the edge function (supabase/dashboard/power-switch.ts).
--
--   * No AI reads it, so it works in every site mode. 3 a day per visitor and 20 a day in all
--     (deleting one doesn't give it back).
--   * The table is private; a card that pings the owner is posted in #twin-review by the edge
--     function (feedback.ts), PC on or off, with Done and Delete... buttons.
--   * Kept until the owner deletes it, also after the chat is deleted or the day is over.

-- ---------------------------------------------------------------------------------------------
-- Tables and counters
-- ---------------------------------------------------------------------------------------------
alter table public.chat_usage
    add column if not exists feedback int not null default 0;
alter table public.chat_usage_daily
    add column if not exists feedback int not null default 0;

create table if not exists public.bot_feedback (
    id          bigint generated always as identity primary key,
    session_id  text not null,
    day         date not null,
    kind        text not null check (kind in ('problem', 'idea')),
    text        text not null check (length(text) between 1 and 2000),
    contact     text check (length(contact) <= 200),
    status      text not null default 'new' check (status in ('new', 'done')),
    message_id  text,   -- the card in #twin-review; 'posting:<epoch>' while it is being posted
    created_at  timestamptz not null default now()
);
alter table public.bot_feedback enable row level security;
revoke all on public.bot_feedback from anon, authenticated;


-- ---------------------------------------------------------------------------------------------
-- The visitor's side (public key): sent | limit (this visitor, 3) | full (everyone, 20) | empty
-- ---------------------------------------------------------------------------------------------
create or replace function public.send_feedback(
    p_session text, p_kind text, p_text text, p_contact text default '')
returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    d date := public.desk_today();
    g public.chat_usage_daily%rowtype;
    u public.chat_usage%rowtype;
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    if length(btrim(coalesce(p_text, ''))) = 0 then return 'empty'; end if;
    insert into public.chat_usage_daily (day) values (d) on conflict (day) do nothing;
    select * into g from public.chat_usage_daily where day = d for update;
    if g.feedback >= 20 then return 'full'; end if;
    perform public.desk_usage_row(p_session, d);
    select * into u from public.chat_usage where session_id = p_session and day = d for update;
    if u.feedback >= 3 then return 'limit'; end if;

    insert into public.bot_feedback (session_id, day, kind, text, contact) values (
        p_session, d, case when p_kind = 'idea' then 'idea' else 'problem' end,
        left(btrim(p_text), 2000),
        nullif(left(btrim(regexp_replace(coalesce(p_contact, ''), '\s+', ' ', 'g')), 200), ''));
    update public.chat_usage set feedback = chat_usage.feedback + 1 where session_id = p_session and day = d;
    update public.chat_usage_daily set feedback = chat_usage_daily.feedback + 1 where day = d;
    -- A line in the visitor's #twin-live thread (made if needed), so the owner sees which chat it came from.
    perform public.live_reopen(p_session, d);
    insert into public.chat_messages (session_id, day, role, text)
    values (p_session, d, 'note', '🛠️ The visitor sent feedback about the bot: its card is in #twin-review.');
    return 'sent';
end $$;


-- ---------------------------------------------------------------------------------------------
-- The owner's side (service key: the edge function)
-- ---------------------------------------------------------------------------------------------
create or replace function public.feedback_info(p_id bigint) returns jsonb
language sql stable security definer set search_path = public, pg_temp as $$
    select to_jsonb(f) || jsonb_build_object(
        'visitor_no', (select v.no from public.visitors v where v.session_id = f.session_id),
        'name', (select v.name from public.visitors v where v.session_id = f.session_id))
    from public.bot_feedback f where f.id = p_id
$$;

-- Claim a card for posting (once; a claim older than a minute was lost). Null = nothing to post.
create or replace function public.feedback_claim(p_id bigint) returns jsonb
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
    update public.bot_feedback set message_id = 'posting:' || extract(epoch from now())::bigint
    where id = p_id and (message_id is null or (message_id like 'posting:%'
          and split_part(message_id, ':', 2)::bigint < extract(epoch from now())::bigint - 60));
    if not found then return null; end if;
    return public.feedback_info(p_id);
end $$;

create or replace function public.feedback_posted(p_id bigint, p_message text) returns void
language sql volatile security definer set search_path = public, pg_temp as $$
    update public.bot_feedback set message_id = nullif(p_message, '') where id = p_id
$$;

create or replace function public.feedback_set(p_id bigint, p_status text) returns jsonb
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
    if p_status not in ('new', 'done') then raise exception 'unknown status'; end if;
    update public.bot_feedback set status = p_status where id = p_id;
    return public.feedback_info(p_id);
end $$;

-- Deleted for good (it may hold contact details). Returns the card's message id, or null if it was gone.
create or replace function public.feedback_delete(p_id bigint) returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    m text;
begin
    delete from public.bot_feedback where id = p_id returning coalesce(message_id, '') into m;
    return m;
end $$;

create or replace function public.feedback_notify() returns trigger
language plpgsql security definer set search_path = public, pg_temp as $$
declare
    c public.desk_config%rowtype;
begin
    select * into c from public.desk_config where id = 1;
    if c.function_url is null or c.function_url = '' then return null; end if;
    perform net.http_post(
        url := c.function_url,
        body := jsonb_build_object('desk', 'feedback', 'id', new.id),
        headers := jsonb_build_object('Content-Type', 'application/json', 'x-desk-secret', c.secret),
        timeout_milliseconds := 8000);
    return null;
end $$;
drop trigger if exists bot_feedback_post on public.bot_feedback;
create trigger bot_feedback_post after insert on public.bot_feedback
    for each row execute function public.feedback_notify();


-- ---------------------------------------------------------------------------------------------
-- Who may call what
-- ---------------------------------------------------------------------------------------------
revoke all on function public.send_feedback(text, text, text, text), public.feedback_info(bigint),
    public.feedback_claim(bigint), public.feedback_posted(bigint, text), public.feedback_set(bigint, text),
    public.feedback_delete(bigint), public.feedback_notify()
    from public, anon, authenticated;
grant execute on function public.send_feedback(text, text, text, text) to anon, authenticated, service_role;
grant execute on function public.feedback_info(bigint), public.feedback_claim(bigint),
    public.feedback_posted(bigint, text), public.feedback_set(bigint, text), public.feedback_delete(bigint)
    to service_role;

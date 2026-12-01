-- 25_weekly_report.sql
-- The weekly report (M3.5): remembers what interviewers looked for with "A good fit?".
-- Needs sql/23 and sql/24. Safe to re-run. No edge function change.
--
--   * match_requirements: one line per requirement of a comparison (the few words and the status).
--     Not the job description, no visitor, no contact details. Private; kept for 180 days.
--   * The site adds them after a comparison that was really counted (sql/23), once per comparison.

create table if not exists public.match_requirements (
    id          bigint generated always as identity primary key,
    day         date not null,
    requirement text not null check (length(requirement) between 2 and 140),
    status      text not null check (status in ('supported', 'partly', 'no_info'))
);
create index if not exists match_requirements_day on public.match_requirements (day);
alter table public.match_requirements enable row level security;
revoke all on public.match_requirements from anon, authenticated;
grant select on public.match_requirements to service_role;

alter table public.chat_usage add column if not exists job_matches_noted int not null default 0;

-- p_items: [{"requirement": "Unity", "status": "supported"}, ...], at most 12; anything else is skipped.
create or replace function public.job_match_note(p_session text, p_items jsonb) returns boolean
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    d date := public.desk_today();
begin
    if p_session is null or p_session !~ '^[A-Za-z0-9-]{8,64}$' then
        raise exception 'invalid session id';
    end if;
    if p_items is null or jsonb_typeof(p_items) <> 'array' then return false; end if;
    update public.chat_usage set job_matches_noted = job_matches_noted + 1
    where session_id = p_session and day = d and job_matches_noted < job_matches;
    if not found then return false; end if;  -- only a comparison that was counted
    insert into public.match_requirements (day, requirement, status)
    select d, x.req, x.st from (
        select btrim(regexp_replace(e.v ->> 'requirement', '\s+', ' ', 'g')) as req, e.v ->> 'status' as st
        from jsonb_array_elements(p_items) with ordinality as e(v, n)
        where e.n <= 12 and jsonb_typeof(e.v) = 'object'
    ) x
    where length(x.req) between 2 and 140 and x.st in ('supported', 'partly', 'no_info');
    delete from public.match_requirements where day < d - 180;
    return true;
end $$;
revoke all on function public.job_match_note(text, jsonb) from public;
grant execute on function public.job_match_note(text, jsonb) to anon, authenticated, service_role;

-- 24_github_learning.sql
-- Learn from GitHub (M3.4), and the background call counter that M3.5 and M3.6 will share.
-- Needs sql/15. Safe to re-run. No edge function change.
--
--   * github_repos:     the last commit the bot has read in each repository.
--   * background_jobs:  the last day each background job finished.
--   * background_usage: model calls made in the background, counted on their own (20 a day by default,
--                       `!limits background <number>`), so they can't use up the visitors' messages.
--                       Nothing runs in low or off mode.
-- All three are private: the bot's service key only. What the owner refused is in `proposals` already
-- (status 'cancelled'), so it needs no table of its own.

create table if not exists public.github_repos (
    repo     text primary key check (length(repo) between 1 and 100),
    last_sha text not null check (length(last_sha) <= 64),
    seen_at  timestamptz not null default now()
);
create table if not exists public.background_jobs (
    name     text primary key check (length(name) between 1 and 50),
    last_day date not null
);
create table if not exists public.background_usage (
    day  date primary key,
    used int not null default 0
);
alter table public.github_repos     enable row level security;
alter table public.background_jobs  enable row level security;
alter table public.background_usage enable row level security;
revoke all on public.github_repos, public.background_jobs, public.background_usage from anon, authenticated;
grant select, insert, update on public.github_repos, public.background_jobs, public.background_usage to service_role;

alter table public.chat_limit_settings add column if not exists background_daily int not null default 20;
alter table public.chat_limit_settings drop constraint if exists chat_limit_settings_background_check;
alter table public.chat_limit_settings add constraint chat_limit_settings_background_check
    check (background_daily between 0 and 1000);

-- Count one background model call: ok | limit | paused (the site is in low or off mode).
create or replace function public.use_background_call() returns text
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
    d   date := public.desk_today();
    cap int;
begin
    if public.desk_mode() <> 'normal' then return 'paused'; end if;
    select background_daily into cap from public.chat_limit_settings where id = 1;
    insert into public.background_usage (day) values (d) on conflict (day) do nothing;
    update public.background_usage set used = used + 1 where day = d and used < coalesce(cap, 20);
    return case when found then 'ok' else 'limit' end;
end $$;
revoke all on function public.use_background_call() from public, anon, authenticated;
grant execute on function public.use_background_call() to service_role;

-- 08_public_category_tree.sql
-- A public-safe view of the category tree for the public site (PLAN.md section H, "known gap").
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run.
-- Safe to re-run. Until it is run, the site still answers, just without category words or paths.
--
-- The public key still has NO access to the categories table itself (sql/06). This function returns
-- only the categories on the path of at least one PUBLIC, ACTIVE fact: the fact's own category and
-- the categories above it. A category that holds only owner-only facts is never returned, so its
-- name can't hint at them.
--
-- It is SECURITY DEFINER (it reads with its owner's rights, past row-level security), so the filter
-- inside it is the whole protection. search_path is pinned so nothing can be swapped in.

create or replace function public.public_category_tree()
returns table (id bigint, name text, parent_id bigint)
language sql
stable
security definer
set search_path = public, pg_temp
as $$
    with recursive up as (
        select c.id, c.name, c.parent_id
        from public.categories c
        join public.facts f on f.category_id = c.id
        where f.visibility = 'public' and f.status = 'active' and c.status = 'active'
        union  -- union, not union all: duplicates are dropped, which also stops any loop
        select p.id, p.name, p.parent_id
        from public.categories p
        join up on p.id = up.parent_id
        where p.status = 'active'
    )
    select up.id, up.name, up.parent_id from up order by up.id;
$$;

revoke all on function public.public_category_tree() from public;
grant execute on function public.public_category_tree() to anon, authenticated, service_role;

-- 10_keyword_topics.sql
-- A taught keyword may belong to SEVERAL topics (e.g. "questions" fits every topic).
--
-- Paste the CONTENTS of this file into the Supabase SQL editor and press Run. Safe to re-run.
-- Until it is run, a new word can still be saved, but only with one topic (the bot says so).
--
-- Before: one active row per keyword. After: one active row per keyword AND topic, so a keyword
-- with three topics is three rows. Reading code merges them (vocab.load_custom_keywords).

drop index if exists public.custom_keywords_active_idx;

create unique index if not exists custom_keywords_active_topic_idx
    on public.custom_keywords (lower(keyword), topic) where status = 'active';

create extension if not exists vector;

create or replace function public.match_posid_test(
  query_embedding vector(1536),
  match_count int default 5
)
returns table (
  id bigint,
  content text,
  metadata jsonb,
  similarity float
)
language sql
stable
as $$
  select
    posid_test.id,
    posid_test.content,
    posid_test.metadata,
    1 - (posid_test.embedding <=> query_embedding) as similarity
  from public.posid_test
  order by posid_test.embedding <=> query_embedding
  limit match_count;
$$;

create or replace function public.match_posid_test2(
  query_embedding vector(1536),
  match_count int default 5
)
returns table (
  id bigint,
  content text,
  metadata jsonb,
  similarity float
)
language sql
stable
as $$
  select
    posid_test2.id,
    posid_test2.content,
    posid_test2.metadata,
    1 - (posid_test2.embedding <=> query_embedding) as similarity
  from public.posid_test2
  order by posid_test2.embedding <=> query_embedding
  limit match_count;
$$;

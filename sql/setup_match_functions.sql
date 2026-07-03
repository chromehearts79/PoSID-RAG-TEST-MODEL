create extension if not exists vector;

create table if not exists public.posid_test (
  id bigint primary key,
  content text not null,
  metadata jsonb not null default '{}'::jsonb,
  embedding vector(1536) not null,
  created_at timestamptz not null default now()
);

create table if not exists public.posid_test2 (
  id bigint primary key,
  content text not null,
  metadata jsonb not null default '{}'::jsonb,
  embedding vector(1536) not null,
  created_at timestamptz not null default now()
);

comment on table public.posid_test is 'Semantic chunking result for PoSID recruitment notice RAG comparison.';
comment on table public.posid_test2 is 'Hierarchical chunking result for PoSID recruitment notice RAG comparison.';

-- Optional performance indexes. Uncomment if your Supabase pgvector version supports HNSW.
-- create index if not exists posid_test_embedding_hnsw_idx
--   on public.posid_test using hnsw (embedding vector_cosine_ops);
-- create index if not exists posid_test2_embedding_hnsw_idx
--   on public.posid_test2 using hnsw (embedding vector_cosine_ops);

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
set search_path = public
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
set search_path = public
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

-- Traffic Mind AI: optional cloud mirror. Local SQLite stays the source of truth.
-- Apply in the Supabase SQL editor (or `supabase db push`).
create table if not exists public.events (
  id         bigint generated always as identity primary key,
  ts         double precision not null,           -- unix seconds (wall clock, set by the controller host)
  type       text not null,
  severity   text not null default 'info',
  origin     text not null default 'simulated' check (origin in ('real','simulated','hardware','operator','system')),
  message    text not null,
  data       jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists events_ts_idx   on public.events (ts desc);
create index if not exists events_type_idx on public.events (type);

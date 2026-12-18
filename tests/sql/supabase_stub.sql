-- The parts of Supabase our migration relies on, for testing on plain Postgres.
create role anon;
create role authenticated;
create role service_role bypassrls;
create schema auth;
create schema extensions;
create table auth.users (
  id uuid primary key,
  email text,
  raw_user_meta_data jsonb not null default '{}',
  created_at timestamptz not null default now()
);
-- An account that exists before the migration runs
insert into auth.users (id, email) values ('00000000-0000-0000-0000-00000000000a', 'admin@example.test');
create schema storage;
create table storage.buckets (
  id text primary key, name text not null, public boolean, file_size_limit bigint, allowed_mime_types text[]
);
grant usage on schema extensions to service_role;  -- Supabase does this by default

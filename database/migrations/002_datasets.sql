-- VisionOps AI database, version 2: public research datasets.
-- Run once in Supabase, after 001: SQL Editor > New query > paste everything > Run.
-- It either finishes completely or changes nothing.

begin;

create table public.datasets (
  id text primary key check (id ~ '^[a-z0-9_]{1,40}$'),
  name text not null,
  license text not null,
  license_url text not null,
  source_url text not null,
  citation text not null,
  summary jsonb not null,
  prepared_at timestamptz not null,
  loaded_at timestamptz not null default now()
);

-- One row per image. The pictures themselves stay on the Modal volume.
create table public.dataset_images (
  id bigint generated always as identity primary key,
  dataset_id text not null references public.datasets (id) on delete cascade,
  category text not null,
  path text not null,
  filename text not null generated always as (regexp_replace(path, '^.*/', '')) stored,
  split text not null check (split in ('train', 'validation', 'test')),
  official_split text not null check (official_split in ('train', 'test')),
  label text not null check (label in ('normal', 'anomaly')),
  defect_type text,
  mask_path text,
  mask_share double precision check (mask_share between 0 and 1),
  width integer,
  height integer,
  bytes integer not null,
  sha256 text not null,
  problems jsonb not null default '[]',
  unique (dataset_id, path),
  -- Models must never see a defect before testing
  check (split = 'test' or label = 'normal'),
  check ((split = 'test') = (official_split = 'test')),
  check ((label = 'anomaly') = (defect_type is not null))
);
create index on public.dataset_images (dataset_id, category, split, label);

create view public.dataset_stats with (security_invoker = true) as
  select dataset_id, category, split, label, defect_type, count(*) as images
  from public.dataset_images
  group by dataset_id, category, split, label, defect_type;

-- Replaces one dataset's records in a single step and writes the audit entry.
create function public.load_dataset(p_actor uuid, p_dataset jsonb, p_images jsonb, p_request_id text)
returns integer
language plpgsql set search_path = '' as $$
declare total integer; dataset text := p_dataset ->> 'id';
begin
  insert into public.datasets as d (id, name, license, license_url, source_url, citation, summary, prepared_at)
  select id, name, license, license_url, source_url, citation, summary, prepared_at
  from jsonb_populate_record(null::public.datasets, p_dataset)
  on conflict (id) do update set
    name = excluded.name, license = excluded.license, license_url = excluded.license_url,
    source_url = excluded.source_url, citation = excluded.citation, summary = excluded.summary,
    prepared_at = excluded.prepared_at, loaded_at = now();

  delete from public.dataset_images where dataset_id = dataset;
  insert into public.dataset_images (dataset_id, category, path, split, official_split, label, defect_type,
                                     mask_path, mask_share, width, height, bytes, sha256, problems)
  select dataset, category, path, split, official_split, label, defect_type,
         mask_path, mask_share, width, height, bytes, sha256, problems
  from jsonb_to_recordset(p_images) as i (
    category text, path text, split text, official_split text, label text, defect_type text, mask_path text,
    mask_share double precision, width integer, height integer, bytes integer, sha256 text, problems jsonb)
  order by path;
  get diagnostics total = row_count;
  perform public.write_audit(p_actor, 'Dataset loaded', dataset, p_request_id);
  return total;
end $$;

-- Only the backend may touch these tables
alter table public.datasets enable row level security;
alter table public.dataset_images enable row level security;
revoke all on public.datasets, public.dataset_images, public.dataset_stats from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;
revoke execute on function public.load_dataset from public, anon, authenticated;
grant all on public.datasets, public.dataset_images to service_role;
grant select on public.dataset_stats to service_role;
grant usage on all sequences in schema public to service_role;
grant execute on function public.load_dataset to service_role;

commit;

notify pgrst, 'reload schema';

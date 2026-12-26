-- VisionOps AI database, version 8: the anomalies table and user accounts.
-- Run once in Supabase, after 007: SQL Editor > New query > paste everything > Run.
-- It either finishes completely or changes nothing.

begin;

-- Anomalies: one row for each unusual thing an inspection found ----------------------------------------------

create table public.anomalies (
  id bigint generated always as identity primary key,
  inspection_id text not null references public.inspections (id) on delete cascade,
  asset_id text not null references public.assets (id),
  -- region: an area of a photo. moment: a stretch of a video. whole: flagged without a clear area
  kind text not null check (kind in ('region', 'moment', 'whole')),
  score double precision not null,
  x double precision, y double precision, width double precision, height double precision,  -- shares of the picture
  area double precision,
  start_ms integer, end_ms integer,
  created_at timestamptz not null default now(),
  check (kind <> 'region' or (x is not null and y is not null and width is not null and height is not null)),
  check (kind <> 'moment' or (start_ms is not null and end_ms >= start_ms))
);
create index on public.anomalies (inspection_id);
create index on public.anomalies (asset_id, created_at desc);

create function public.save_anomalies(p_inspection public.inspections) returns void
language plpgsql set search_path = '' as $$
declare i alias for p_inspection;
begin
  delete from public.anomalies where inspection_id = i.id;
  if i.status <> 'completed' or i.is_anomaly is not true then return; end if;
  if i.source = 'video' then
    insert into public.anomalies (inspection_id, asset_id, kind, score, start_ms, end_ms, created_at)
    select i.id, i.asset_id, 'moment', (e ->> 'peak_score')::double precision, (e ->> 'start_ms')::integer,
           (e ->> 'end_ms')::integer, i.created_at
    from jsonb_array_elements(coalesce(i.details -> 'events', '[]')) e;
  else
    insert into public.anomalies (inspection_id, asset_id, kind, score, x, y, width, height, area, created_at)
    select i.id, i.asset_id, 'region', (r ->> 'score')::double precision, (r ->> 'x')::double precision,
           (r ->> 'y')::double precision, (r ->> 'width')::double precision, (r ->> 'height')::double precision,
           (r ->> 'area')::double precision, i.created_at
    from jsonb_array_elements(coalesce(i.details -> 'regions', '[]')) r;
  end if;
  if not found then
    insert into public.anomalies (inspection_id, asset_id, kind, score, created_at)
    values (i.id, i.asset_id, 'whole', coalesce(i.score, 0), i.created_at);
  end if;
end $$;

-- Written by the database itself, so an inspection and its anomalies can never disagree.
create function public.on_inspection_result() returns trigger
language plpgsql set search_path = '' as $$
begin
  perform public.save_anomalies(new);
  return null;
end $$;
create trigger save_anomalies_of_inspection after insert or update of status, is_anomaly on public.inspections
  for each row execute function public.on_inspection_result();

-- Inspections from before this version
select public.save_anomalies(i) from public.inspections i where i.status = 'completed' and i.is_anomaly;

-- Users -------------------------------------------------------------------------------------------------------

alter table public.profiles add column is_active boolean not null default true;

-- An admin changes the name, the role or the access of another person. Nobody can change their own role or access,
-- so there is always an admin left.
create function public.update_user(p_actor uuid, p_id uuid, p_changes jsonb, p_request_id text) returns void
language plpgsql set search_path = '' as $$
declare person public.profiles; field text; new_value text; old_value text;
begin
  perform pg_advisory_xact_lock(8001);  -- two admins cannot remove each other at the same moment
  if not exists (select 1 from public.profiles where user_id = p_actor and role = 'admin' and is_active) then
    raise exception using errcode = 'PT403', message = 'Only an admin can change users.';
  end if;
  select * into person from public.profiles where user_id = p_id for update;
  if not found then
    raise exception using errcode = 'PT404', message = 'That user does not exist.';
  end if;
  if p_actor = p_id and (coalesce(p_changes ->> 'role', person.role) <> person.role
                         or coalesce((p_changes ->> 'is_active')::boolean, true) is false) then
    raise exception using errcode = 'PT409', message = 'You cannot change your own role or turn off your own account.';
  end if;
  foreach field in array array['name', 'role', 'is_active'] loop
    new_value := p_changes ->> field;
    old_value := to_jsonb(person) ->> field;
    if new_value is null or new_value = old_value then continue; end if;
    perform public.write_audit(p_actor, case field
      when 'name' then 'User renamed'
      when 'role' then format('User role changed from %s to %s', old_value, new_value)
      else case new_value when 'true' then 'User account turned on' else 'User account turned off' end
    end, p_id::text, p_request_id);
  end loop;
  update public.profiles set
    name = coalesce(p_changes ->> 'name', name), role = coalesce(p_changes ->> 'role', role),
    is_active = coalesce((p_changes ->> 'is_active')::boolean, is_active)
  where user_id = p_id;
end $$;

-- Only the backend may use the new parts ----------------------------------------------------------------------

alter table public.anomalies enable row level security;
revoke all on public.anomalies from anon, authenticated;
grant all on public.anomalies to service_role;
revoke execute on function public.save_anomalies, public.on_inspection_result, public.update_user
  from public, anon, authenticated;
grant execute on function public.save_anomalies, public.on_inspection_result, public.update_user to service_role;

commit;

notify pgrst, 'reload schema';

-- VisionOps AI database, version 1.
-- Run once in Supabase: SQL Editor > New query > paste everything > Run.
-- It either finishes completely or changes nothing.

begin;

create extension if not exists vector with schema extensions;

-- Readable IDs such as INC-0001
create function public.next_code(prefix text, seq regclass) returns text
language sql volatile set search_path = '' as $$
  select prefix || '-' || lpad(n.v, greatest(length(n.v), 4), '0')
  from (select nextval(seq)::text as v) n
$$;

create sequence public.asset_seq;
create sequence public.inspection_seq;
create sequence public.document_seq;
create sequence public.run_seq;
create sequence public.approval_seq;
create sequence public.incident_seq;
create sequence public.rule_seq;

-- People and equipment ------------------------------------------------------

create table public.profiles (
  user_id uuid primary key references auth.users (id) on delete cascade,
  name text not null,
  role text not null default 'operator' check (role in ('operator', 'engineer', 'admin')),
  created_at timestamptz not null default now()
);

create table public.assets (
  id text primary key default public.next_code('AST', 'public.asset_seq'),
  name text not null unique check (length(name) between 1 and 120),
  category text not null check (length(category) between 1 and 60),
  location text not null default '',
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

-- Research and vision -------------------------------------------------------

create table public.experiments (
  id bigint generated always as identity primary key,
  dataset text not null,
  category text not null,
  method text not null,
  seed integer not null,
  config jsonb not null default '{}',
  metrics jsonb not null,
  notebook_url text,
  commit_sha text,
  created_at timestamptz not null default now()
);

create table public.model_versions (
  id bigint generated always as identity primary key,
  experiment_id bigint references public.experiments (id),
  method text not null,
  category text not null,
  threshold double precision not null,
  weights_path text not null,
  is_active boolean not null default false,
  created_at timestamptz not null default now()
);
create unique index one_active_model_per_category on public.model_versions (category) where is_active;

create table public.inspections (
  id text primary key default public.next_code('INS', 'public.inspection_seq'),
  asset_id text not null references public.assets (id),
  model_version_id bigint references public.model_versions (id),
  created_by uuid references public.profiles (user_id) on delete set null,
  source text not null check (source in ('image', 'webcam', 'video')),
  status text not null default 'processing' check (status in ('processing', 'completed', 'failed')),
  file_path text,
  score double precision,
  threshold double precision,
  is_anomaly boolean,
  heatmap_path text,
  latency_ms integer,
  error text,
  created_at timestamptz not null default now()
);
create index on public.inspections (created_at desc);
create index on public.inspections (asset_id, created_at desc);

create table public.inspection_frames (
  inspection_id text not null references public.inspections (id) on delete cascade,
  timestamp_ms integer not null,
  score double precision not null,
  is_anomaly boolean not null,
  heatmap_path text,
  primary key (inspection_id, timestamp_ms)
);

-- Knowledge -----------------------------------------------------------------

create table public.documents (
  id text primary key default public.next_code('DOC', 'public.document_seq'),
  title text not null,
  license text not null,
  source_url text,
  file_path text,
  pages integer,
  status text not null default 'processing' check (status in ('processing', 'ready', 'failed')),
  uploaded_by uuid references public.profiles (user_id) on delete set null,
  created_at timestamptz not null default now()
);

create table public.document_chunks (
  id bigint generated always as identity primary key,
  document_id text not null references public.documents (id) on delete cascade,
  page integer not null,
  chunk_index integer not null,
  content text not null,
  embedding extensions.vector(384),
  unique (document_id, chunk_index)
);

create table public.conversations (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles (user_id) on delete cascade,
  title text not null default '',
  created_at timestamptz not null default now()
);

create table public.messages (
  id bigint generated always as identity primary key,
  conversation_id uuid not null references public.conversations (id) on delete cascade,
  role text not null check (role in ('user', 'assistant')),
  content text not null,
  cited_chunk_ids bigint[] not null default '{}',
  model text,
  tokens_used integer,
  created_at timestamptz not null default now()
);
create index on public.messages (conversation_id, id);

-- Agent and approvals -------------------------------------------------------

create table public.agent_runs (
  id text primary key default public.next_code('RUN', 'public.run_seq'),
  goal text not null,
  trigger text not null default 'manual' check (trigger in ('manual', 'automation')),
  inspection_id text references public.inspections (id) on delete set null,
  status text not null default 'running'
    check (status in ('running', 'waiting_approval', 'completed', 'failed', 'cancelled')),
  started_by uuid references public.profiles (user_id) on delete set null,
  created_at timestamptz not null default now(),
  finished_at timestamptz
);

create table public.agent_steps (
  run_id text not null references public.agent_runs (id) on delete cascade,
  step_no integer not null,
  tool text not null,
  input jsonb not null default '{}',
  output jsonb,
  status text not null,
  latency_ms integer,
  created_at timestamptz not null default now(),
  primary key (run_id, step_no)
);

create table public.approvals (
  id text primary key default public.next_code('APR', 'public.approval_seq'),
  run_id text references public.agent_runs (id) on delete set null,
  action text not null check (action in ('create_incident')),
  payload jsonb not null,
  status text not null default 'pending' check (status in ('pending', 'approved', 'rejected')),
  reviewer_id uuid references public.profiles (user_id) on delete set null,
  reason text,
  created_at timestamptz not null default now(),
  decided_at timestamptz
);

-- Operations ----------------------------------------------------------------

create table public.incidents (
  id text primary key default public.next_code('INC', 'public.incident_seq'),
  title text not null check (length(title) between 1 and 200),
  description text not null default '',
  severity text not null check (severity in ('low', 'medium', 'high', 'critical')),
  status text not null default 'open' check (status in ('open', 'scheduled', 'in_progress', 'resolved')),
  asset_id text not null references public.assets (id),
  inspection_id text references public.inspections (id) on delete set null,
  approval_id text unique references public.approvals (id) on delete set null,
  assignee text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index on public.incidents (created_at desc);

create table public.incident_events (
  id bigint generated always as identity primary key,
  incident_id text not null references public.incidents (id) on delete cascade,
  actor text not null,
  event text not null,
  created_at timestamptz not null default now()
);
create index on public.incident_events (incident_id, id);

create table public.automation_rules (
  id text primary key default public.next_code('RUL', 'public.rule_seq'),
  name text not null check (length(name) between 1 and 120),
  trigger text not null check (trigger in ('anomaly_detected')),
  min_score double precision not null check (min_score between 0 and 1),
  action text not null check (action in ('start_agent_run')),
  is_enabled boolean not null default false,
  created_at timestamptz not null default now()
);

create table public.automation_runs (
  id bigint generated always as identity primary key,
  rule_id text not null references public.automation_rules (id) on delete cascade,
  inspection_id text references public.inspections (id) on delete set null,
  agent_run_id text references public.agent_runs (id) on delete set null,
  status text not null,
  error text,
  created_at timestamptz not null default now()
);
create index on public.automation_runs (rule_id, id desc);

-- actor_id has no foreign key on purpose: entries must outlive the account.
create table public.audit_logs (
  id bigint generated always as identity primary key,
  actor_id uuid,
  actor text not null,
  action text not null,
  target_id text,
  request_id text,
  created_at timestamptz not null default now()
);
create index on public.audit_logs (created_at desc);

create function public.block_audit_changes() returns trigger
language plpgsql set search_path = '' as $$
begin
  raise exception 'Audit entries cannot be changed or deleted.';
end $$;

create trigger audit_logs_append_only before update or delete on public.audit_logs
  for each row execute function public.block_audit_changes();
create trigger audit_logs_no_truncate before truncate on public.audit_logs
  for each statement execute function public.block_audit_changes();

-- A profile for every account. The first account becomes the admin ----------

create function public.create_profile() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.profiles (user_id, name, role)
  values (
    new.id,
    coalesce(nullif(new.raw_user_meta_data ->> 'full_name', ''), split_part(new.email, '@', 1), 'User'),
    case when exists (select 1 from public.profiles) then 'operator' else 'admin' end
  );
  return new;
end $$;

create trigger create_profile_for_new_user after insert on auth.users
  for each row execute function public.create_profile();

-- Accounts made before this script ran
insert into public.profiles (user_id, name, role)
select id, coalesce(split_part(email, '@', 1), 'User'),
       case when row_number() over (order by created_at, id) = 1 then 'admin' else 'operator' end
from auth.users;

-- Writes. Each function saves the change and its audit entry together -------
-- Error codes PT404 and PT409 reach the API as HTTP 404 and 409.

create function public.write_audit(p_actor uuid, p_action text, p_target text, p_request_id text) returns text
language plpgsql set search_path = '' as $$
declare
  actor_name text := coalesce((select name from public.profiles where user_id = p_actor), 'system');
begin
  insert into public.audit_logs (actor_id, actor, action, target_id, request_id)
  values (p_actor, actor_name, p_action, p_target, p_request_id);
  return actor_name;
end $$;

create function public.create_asset(
  p_actor uuid, p_name text, p_category text, p_location text, p_request_id text
) returns text
language plpgsql set search_path = '' as $$
declare new_id text;
begin
  insert into public.assets (name, category, location) values (p_name, p_category, p_location)
  on conflict (name) do nothing returning id into new_id;
  if new_id is null then
    raise exception using errcode = 'PT409', message = 'A machine with that name already exists.';
  end if;
  perform public.write_audit(p_actor, 'Machine added', new_id, p_request_id);
  return new_id;
end $$;

create function public.create_incident(
  p_actor uuid, p_title text, p_asset_id text, p_severity text, p_description text, p_request_id text,
  p_inspection_id text default null, p_approval_id text default null
) returns text
language plpgsql set search_path = '' as $$
declare new_id text; actor_name text;
begin
  if not exists (select 1 from public.assets where id = p_asset_id) then
    raise exception using errcode = 'PT404', message = 'That machine does not exist.';
  end if;
  insert into public.incidents (title, asset_id, severity, description, inspection_id, approval_id)
  values (p_title, p_asset_id, p_severity, coalesce(p_description, ''), p_inspection_id, p_approval_id)
  returning id into new_id;
  actor_name := public.write_audit(p_actor, 'Incident created', new_id, p_request_id);
  insert into public.incident_events (incident_id, actor, event) values (new_id, actor_name, 'Incident created');
  return new_id;
end $$;

create function public.update_incident(p_actor uuid, p_id text, p_changes jsonb, p_request_id text) returns void
language plpgsql set search_path = '' as $$
declare
  current_row jsonb; field text; old_value text; new_value text; change text; actor_name text;
begin
  select to_jsonb(i) into current_row from public.incidents i where i.id = p_id for update;
  if current_row is null then
    raise exception using errcode = 'PT404', message = 'That incident does not exist.';
  end if;
  foreach field in array array['status', 'severity', 'assignee'] loop
    if not p_changes ? field then continue; end if;
    old_value := current_row ->> field;
    new_value := p_changes ->> field;
    if old_value is not distinct from new_value then continue; end if;
    execute format('update public.incidents set %I = $1, updated_at = now() where id = $2', field)
      using new_value, p_id;
    change := format('%s changed from %s to %s', initcap(field),
                     coalesce(old_value, 'none'), coalesce(new_value, 'none'));
    actor_name := public.write_audit(p_actor, change, p_id, p_request_id);
    insert into public.incident_events (incident_id, actor, event) values (p_id, actor_name, change);
  end loop;
end $$;

create function public.decide_approval(
  p_actor uuid, p_id text, p_decision text, p_reason text, p_request_id text
) returns text
language plpgsql set search_path = '' as $$
declare request public.approvals; incident_id text;
begin
  select * into request from public.approvals where id = p_id for update;
  if not found then
    raise exception using errcode = 'PT404', message = 'That request does not exist.';
  end if;
  if request.status <> 'pending' then
    raise exception using errcode = 'PT409', message = 'This request was already decided.';
  end if;
  update public.approvals
  set status = p_decision, reviewer_id = p_actor, reason = p_reason, decided_at = now()
  where id = p_id;
  perform public.write_audit(p_actor, 'Request ' || p_decision, p_id, p_request_id);
  if p_decision = 'approved' then
    incident_id := public.create_incident(
      p_actor, request.payload ->> 'title', request.payload ->> 'asset_id', request.payload ->> 'severity',
      request.payload ->> 'description', p_request_id, request.payload ->> 'inspection_id', p_id
    );
  end if;
  return incident_id;
end $$;

create function public.create_rule(
  p_actor uuid, p_name text, p_trigger text, p_min_score double precision, p_action text,
  p_is_enabled boolean, p_request_id text
) returns text
language plpgsql set search_path = '' as $$
declare new_id text;
begin
  insert into public.automation_rules (name, trigger, min_score, action, is_enabled)
  values (p_name, p_trigger, p_min_score, p_action, p_is_enabled) returning id into new_id;
  perform public.write_audit(p_actor, 'Rule created', new_id, p_request_id);
  return new_id;
end $$;

create function public.switch_rule(p_actor uuid, p_id text, p_enabled boolean, p_request_id text) returns void
language plpgsql set search_path = '' as $$
begin
  update public.automation_rules set is_enabled = p_enabled where id = p_id;
  if not found then
    raise exception using errcode = 'PT404', message = 'That rule does not exist.';
  end if;
  perform public.write_audit(p_actor, case when p_enabled then 'Rule turned on' else 'Rule turned off' end,
                             p_id, p_request_id);
end $$;

create function public.dashboard_summary() returns jsonb
language sql stable set search_path = '' as $$
  with recent as (
    select (created_at at time zone 'UTC')::date as day, coalesce(is_anomaly, false) as flagged
    from public.inspections
    where status = 'completed'
      and (created_at at time zone 'UTC')::date > (now() at time zone 'UTC')::date - 14
  )
  select jsonb_build_object(
    'machines', (select count(*) from public.assets where is_active),
    'active_incidents', (select count(*) from public.incidents where status <> 'resolved'),
    'resolved_incidents', (select count(*) from public.incidents where status = 'resolved'),
    'pending_maintenance', (select count(*) from public.incidents where status = 'scheduled'),
    'anomalies', (select count(*) from recent where flagged),
    'severity', (select coalesce(jsonb_object_agg(severity, n), '{}') from (
        select severity, count(*) as n from public.incidents where status <> 'resolved' group by severity) s),
    'daily', (select coalesce(jsonb_agg(d order by d.date), '[]') from (
        select day as date, count(*) filter (where not flagged) as normal,
               count(*) filter (where flagged) as anomalous
        from recent group by day) d),
    'activity', (select coalesce(jsonb_agg(a order by a.created_at desc), '[]') from (
        select created_at, actor, action, target_id from public.audit_logs
        order by created_at desc, id desc limit 6) a)
  )
$$;

-- Only the backend may touch these tables -----------------------------------

alter table public.profiles enable row level security;
alter table public.assets enable row level security;
alter table public.experiments enable row level security;
alter table public.model_versions enable row level security;
alter table public.inspections enable row level security;
alter table public.inspection_frames enable row level security;
alter table public.documents enable row level security;
alter table public.document_chunks enable row level security;
alter table public.conversations enable row level security;
alter table public.messages enable row level security;
alter table public.agent_runs enable row level security;
alter table public.agent_steps enable row level security;
alter table public.approvals enable row level security;
alter table public.incidents enable row level security;
alter table public.incident_events enable row level security;
alter table public.automation_rules enable row level security;
alter table public.automation_runs enable row level security;
alter table public.audit_logs enable row level security;

revoke all on all tables in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;
revoke execute on all functions in schema public from public, anon, authenticated;

grant usage on schema public to service_role;
grant all on all tables in schema public to service_role;
grant all on all sequences in schema public to service_role;
grant execute on all functions in schema public to service_role;
revoke update, delete, truncate on public.audit_logs from service_role;

commit;

-- Let the API see the new tables straight away
notify pgrst, 'reload schema';

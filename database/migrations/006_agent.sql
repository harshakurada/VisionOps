-- VisionOps AI database, version 6: the incident investigation agent.
-- Run once in Supabase, after 005: SQL Editor > New query > paste everything > Run.
-- It either finishes completely or changes nothing.

begin;

alter table public.agent_runs add column incident_id text references public.incidents (id) on delete cascade;
alter table public.agent_runs add column report jsonb;
alter table public.agent_runs add column outcome text
  check (outcome in ('ticket_proposed', 'ticket_created', 'ticket_rejected', 'person_needed'));
alter table public.agent_runs add column error text;
alter table public.agent_runs add column model text;
alter table public.agent_runs add column tokens_used integer;
-- One investigation of an incident at a time
create unique index agent_runs_one_per_incident on public.agent_runs (incident_id)
  where status in ('running', 'waiting_approval');

-- Who chose a step: a fixed rule in our code, the language model, or a person
alter table public.agent_steps add column chosen_by text not null default 'rule'
  check (chosen_by in ('rule', 'model', 'person'));
alter table public.agent_steps add column why text not null default '';

alter table public.approvals drop constraint approvals_action_check;
alter table public.approvals add constraint approvals_action_check
  check (action in ('create_incident', 'create_maintenance_ticket'));

-- A ticket cannot exist without the approval it came from. Its progress is the status of its incident.
create sequence public.ticket_seq;
create table public.maintenance_tickets (
  id text primary key default public.next_code('TKT', 'public.ticket_seq'),
  incident_id text not null references public.incidents (id) on delete cascade,
  approval_id text not null unique references public.approvals (id),
  title text not null check (length(title) between 1 and 200),
  description text not null,
  priority text not null check (priority in ('low', 'medium', 'high', 'critical')),
  created_at timestamptz not null default now()
);
create index on public.maintenance_tickets (incident_id);

-- Shown inside the app. Nothing is sent by email or phone.
create table public.notifications (
  id bigint generated always as identity primary key,
  run_id text references public.agent_runs (id) on delete cascade,
  incident_id text references public.incidents (id) on delete cascade,
  title text not null,
  message text not null,
  created_at timestamptz not null default now()
);
create index on public.notifications (created_at desc);

create function public.start_investigation(p_actor uuid, p_incident_id text, p_request_id text) returns text
language plpgsql set search_path = '' as $$
declare incident public.incidents; new_id text; actor_name text;
begin
  select * into incident from public.incidents where id = p_incident_id for update;
  if not found then
    raise exception using errcode = 'PT404', message = 'That incident does not exist.';
  end if;
  if incident.status = 'resolved' then
    raise exception using errcode = 'PT409', message = 'This incident is already resolved.';
  end if;
  if exists (select 1 from public.maintenance_tickets where incident_id = p_incident_id) then
    raise exception using errcode = 'PT409', message = 'This incident already has a maintenance ticket.';
  end if;
  insert into public.agent_runs (goal, incident_id, inspection_id, started_by)
  values (left(format('Investigate %s: %s', incident.id, incident.title), 300), incident.id,
          incident.inspection_id, p_actor)
  on conflict (incident_id) where status in ('running', 'waiting_approval') do nothing
  returning id into new_id;
  if new_id is null then
    raise exception using errcode = 'PT409',
      message = 'This incident is already being investigated, or a proposal for it is waiting for approval.';
  end if;
  actor_name := public.write_audit(p_actor, 'Investigation started', new_id, p_request_id);
  insert into public.incident_events (incident_id, actor, event)
  values (incident.id, actor_name, format('Investigation %s started', new_id));
  return new_id;
end $$;

-- Records a step and its audit entry. Returns false when the run was stopped, so that the agent stops too.
create function public.save_step(p_run_id text, p_step jsonb) returns boolean
language plpgsql set search_path = '' as $$
declare run public.agent_runs;
begin
  select * into run from public.agent_runs where id = p_run_id for update;
  if not found then
    raise exception using errcode = 'PT404', message = 'That run does not exist.';
  end if;
  insert into public.agent_steps (run_id, step_no, tool, input, output, status, latency_ms, chosen_by, why)
  values (p_run_id, 1 + coalesce((select max(step_no) from public.agent_steps where run_id = p_run_id), 0),
          p_step ->> 'tool', coalesce(p_step -> 'input', '{}'), p_step -> 'output', p_step ->> 'status',
          (p_step ->> 'latency_ms')::integer, p_step ->> 'chosen_by', coalesce(p_step ->> 'why', ''));
  if p_step ->> 'chosen_by' <> 'person' then  -- what a person does has its own audit entry
    insert into public.audit_logs (actor_id, actor, action, target_id)
    values (run.started_by, 'Agent', format('Tool %s: %s', p_step ->> 'tool', p_step ->> 'status'), p_run_id);
  end if;
  return run.status in ('running', 'waiting_approval');
end $$;

-- p_changes may hold report, error, model, tokens_used, outcome and status. Only a running run can change status.
create function public.update_run(p_id text, p_changes jsonb) returns void
language plpgsql set search_path = '' as $$
declare run public.agent_runs; new_status text := p_changes ->> 'status';
begin
  select * into run from public.agent_runs where id = p_id for update;
  if run.status <> 'running' then new_status := null; end if;
  update public.agent_runs set
    report = coalesce(p_changes -> 'report', report),
    model = coalesce(p_changes ->> 'model', model),
    tokens_used = coalesce((p_changes ->> 'tokens_used')::integer, tokens_used),
    status = coalesce(new_status, status),
    outcome = case when new_status is null then outcome else p_changes ->> 'outcome' end,
    error = case when new_status is null then error else p_changes ->> 'error' end,
    finished_at = case when new_status is null then finished_at else now() end
  where id = p_id;
  if new_status is not null then
    insert into public.audit_logs (actor_id, actor, action, target_id)
    values (run.started_by, 'Agent', 'Investigation ' || new_status, p_id);
  end if;
end $$;

-- Asks a person. Nothing is created until decide_approval is called.
create function public.request_ticket(p_run_id text, p_payload jsonb) returns text
language plpgsql set search_path = '' as $$
declare run public.agent_runs; new_id text;
begin
  select * into run from public.agent_runs where id = p_run_id for update;
  if run.status is distinct from 'running' then
    raise exception using errcode = 'PT409', message = 'This run was stopped.';
  end if;
  insert into public.approvals (run_id, action, payload)
  values (p_run_id, 'create_maintenance_ticket', p_payload) returning id into new_id;
  update public.agent_runs set status = 'waiting_approval', outcome = 'ticket_proposed' where id = p_run_id;
  insert into public.audit_logs (actor_id, actor, action, target_id)
  values (run.started_by, 'Agent', 'Approval requested', new_id);
  return new_id;
end $$;

create function public.add_notification(p_run_id text, p_incident_id text, p_title text, p_message text) returns bigint
language sql set search_path = '' as $$
  insert into public.notifications (run_id, incident_id, title, message)
  values (p_run_id, p_incident_id, p_title, p_message) returning id
$$;

create function public.cancel_run(p_actor uuid, p_id text, p_request_id text) returns void
language plpgsql set search_path = '' as $$
declare run public.agent_runs;
begin
  select * into run from public.agent_runs where id = p_id for update;
  if not found then
    raise exception using errcode = 'PT404', message = 'That run does not exist.';
  end if;
  if run.status not in ('running', 'waiting_approval') then
    raise exception using errcode = 'PT409', message = 'This run has already ended.';
  end if;
  update public.approvals
  set status = 'rejected', reviewer_id = p_actor, reason = 'The run was cancelled.', decided_at = now()
  where run_id = p_id and status = 'pending';
  update public.agent_runs set status = 'cancelled', outcome = null, finished_at = now() where id = p_id;
  perform public.write_audit(p_actor, 'Investigation cancelled', p_id, p_request_id);
end $$;

-- A restart stops every running investigation. Those waiting for a person are not affected.
create function public.fail_runs(p_error text) returns integer
language plpgsql set search_path = '' as $$
declare total integer;
begin
  update public.agent_runs set status = 'failed', error = p_error, finished_at = now() where status = 'running';
  get diagnostics total = row_count;
  return total;
end $$;

-- As before, and now also for tickets. The run is always locked before its request, so two people cannot block
-- each other. The decision, the ticket and the audit entries are saved together or not at all.
create or replace function public.decide_approval(
  p_actor uuid, p_id text, p_decision text, p_reason text, p_request_id text
) returns text
language plpgsql set search_path = '' as $$
declare request public.approvals; incident public.incidents; created_id text; actor_name text;
begin
  perform 1 from public.agent_runs
  where id = (select run_id from public.approvals where id = p_id) for update;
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
  actor_name := public.write_audit(p_actor, 'Request ' || p_decision, p_id, p_request_id);

  if request.action = 'create_incident' then
    if p_decision = 'approved' then
      created_id := public.create_incident(
        p_actor, request.payload ->> 'title', request.payload ->> 'asset_id', request.payload ->> 'severity',
        request.payload ->> 'description', p_request_id, request.payload ->> 'inspection_id', p_id
      );
    end if;
    return created_id;
  end if;

  if p_decision = 'approved' then
    select * into incident from public.incidents where id = request.payload ->> 'incident_id' for update;
    if not found then
      raise exception using errcode = 'PT404', message = 'That incident does not exist.';
    end if;
    if incident.status = 'resolved' then
      raise exception using errcode = 'PT409',
        message = 'The incident was resolved in the meantime. Reject this request instead.';
    end if;
    insert into public.maintenance_tickets (incident_id, approval_id, title, description, priority)
    values (incident.id, p_id, request.payload ->> 'title', request.payload ->> 'description',
            request.payload ->> 'severity')
    returning id into created_id;
    perform public.write_audit(p_actor, 'Maintenance ticket created', created_id, p_request_id);
    insert into public.incident_events (incident_id, actor, event)
    values (incident.id, actor_name, format('Maintenance ticket %s approved and created', created_id));
    if incident.status = 'open' then
      perform public.update_incident(p_actor, incident.id, '{"status": "scheduled"}', p_request_id);
    end if;
    if request.run_id is not null then
      perform public.save_step(request.run_id, jsonb_build_object(
        'tool', 'create_maintenance_ticket', 'status', 'completed', 'chosen_by', 'person',
        'why', 'Approved by ' || actor_name, 'input', jsonb_build_object('approval_id', p_id),
        'output', jsonb_build_object('ticket_id', created_id)));
    end if;
  end if;
  update public.agent_runs
  set status = 'completed', finished_at = now(),
      outcome = case when p_decision = 'approved' then 'ticket_created' else 'ticket_rejected' end
  where id = request.run_id;
  return created_id;
end $$;

alter table public.maintenance_tickets enable row level security;
alter table public.notifications enable row level security;
revoke all on public.maintenance_tickets, public.notifications from anon, authenticated;
revoke all on sequence public.ticket_seq from anon, authenticated;
grant all on public.maintenance_tickets, public.notifications to service_role;
grant all on sequence public.ticket_seq to service_role;
revoke execute on function public.start_investigation, public.save_step, public.update_run, public.request_ticket,
  public.add_notification, public.cancel_run, public.fail_runs from public, anon, authenticated;
grant execute on function public.start_investigation, public.save_step, public.update_run, public.request_ticket,
  public.add_notification, public.cancel_run, public.fail_runs to service_role;

commit;

notify pgrst, 'reload schema';

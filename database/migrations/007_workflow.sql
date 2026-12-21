-- VisionOps AI database, version 7: the maintenance workflow.
-- Run once in Supabase, after 006: SQL Editor > New query > paste everything > Run.
-- It either finishes completely or changes nothing.

begin;

-- Technicians. A simulated directory: these are not real people, and admins can change it in the app ----------

create sequence public.technician_seq;
create table public.technicians (
  id text primary key default public.next_code('TEC', 'public.technician_seq'),
  name text not null unique check (length(name) between 1 and 120),
  skills text[] not null default '{}',  -- product categories. Empty means any machine
  max_open integer not null default 3 check (max_open between 1 and 20),
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);
insert into public.technicians (name, skills) values
  ('Simulated technician A', '{bottle,capsule,capsules,pill,candle,cashew,chewinggum,fryum,macaroni1,macaroni2,pipe_fryum}'),
  ('Simulated technician B', '{cable,transistor,pcb1,pcb2,pcb3,pcb4}'),
  ('Simulated technician C', '{metal_nut,screw,grid,zipper,toothbrush,hazelnut}'),
  ('Simulated technician D', '{}');

-- Priority. Every matching rule is found, and the highest priority wins ---------------------------------------

create table public.priority_rules (
  id bigint generated always as identity primary key,
  name text not null unique,
  priority text not null check (priority in ('low', 'medium', 'high', 'critical')),
  min_score double precision not null check (min_score between 0 and 1),
  min_flagged integer not null check (min_flagged >= 1)  -- flagged inspections of the machine in 24 hours
);
insert into public.priority_rules (name, priority, min_score, min_flagged) values
  ('Flagged', 'medium', 0, 1),
  ('Very unusual', 'high', 0.8, 1),
  ('Repeated', 'high', 0, 3),
  ('Very unusual and repeated', 'critical', 0.9, 3);

-- A person's check of a flagged inspection. Confirming it creates the incident --------------------------------

alter table public.inspections add column verdict text check (verdict in ('confirmed', 'false_alarm'));
alter table public.inspections add column verified_by uuid references public.profiles (user_id) on delete set null;
alter table public.inspections add column verified_at timestamptz;

-- The eight statuses ------------------------------------------------------------------------------------------

alter table public.incidents add column technician_id text references public.technicians (id);
alter table public.incidents add column resolution text;  -- what was done, or why it was rejected
alter table public.incidents add column closed_at timestamptz;
create index on public.incidents (technician_id);
alter table public.notifications add column recipient text not null default 'Supervisors';

alter table public.incidents drop constraint incidents_status_check;
with moved as (
  select i.id, i.status as old_status, case
    when i.status = 'resolved' then 'resolved'
    when exists (select 1 from public.approvals a where a.status = 'pending'
                 and a.action = 'create_maintenance_ticket' and a.payload ->> 'incident_id' = i.id)
      then 'awaiting_approval'
    when exists (select 1 from public.agent_runs r where r.incident_id = i.id and r.status = 'running')
      then 'under_investigation'
    when i.status = 'in_progress' then 'in_progress'
    when exists (select 1 from public.maintenance_tickets t where t.incident_id = i.id) then 'approved'
    else 'new' end as new_status
  from public.incidents i
), changed as (
  update public.incidents i set status = moved.new_status from moved
  where i.id = moved.id and moved.old_status <> moved.new_status
  returning i.id, moved.old_status, moved.new_status
)
insert into public.incident_events (incident_id, actor, event)
select id, 'system', format('Status renamed from %s to %s by database version 7', old_status, new_status) from changed;
alter table public.incidents alter column status set default 'new';
alter table public.incidents add constraint incidents_status_check check (status in (
  'new', 'under_investigation', 'awaiting_approval', 'approved', 'assigned', 'in_progress', 'resolved', 'rejected'));

-- Small helpers -----------------------------------------------------------------------------------------------

-- One change, in the incident's history and in the audit log. p_name replaces the person's name for the
-- agent and for automatic steps; actor_id still says which person they acted for.
create function public.log_incident(p_actor uuid, p_name text, p_id text, p_event text, p_request_id text) returns void
language plpgsql set search_path = '' as $$
declare who text := coalesce(p_name, (select name from public.profiles where user_id = p_actor), 'system');
begin
  insert into public.audit_logs (actor_id, actor, action, target_id, request_id)
  values (p_actor, who, p_event, p_id, p_request_id);
  insert into public.incident_events (incident_id, actor, event) values (p_id, who, p_event);
end $$;

create function public.notify_team(p_id text, p_run_id text, p_recipient text, p_title text, p_message text) returns void
language sql set search_path = '' as $$
  insert into public.notifications (incident_id, run_id, recipient, title, message)
  values (p_id, p_run_id, p_recipient, p_title, p_message)
$$;

-- The only place that changes a status, so no step of the workflow can be skipped.
create function public.set_incident_status(
  p_actor uuid, p_name text, p_id text, p_status text, p_note text, p_request_id text
) returns void
language plpgsql set search_path = '' as $$
declare old_status text;
begin
  select status into old_status from public.incidents where id = p_id for update;
  if not found then
    raise exception using errcode = 'PT404', message = 'That incident does not exist.';
  end if;
  if (old_status || '>' || p_status) <> all (array[
    'new>under_investigation', 'new>awaiting_approval', 'new>rejected',
    'under_investigation>new', 'under_investigation>awaiting_approval', 'under_investigation>rejected',
    'awaiting_approval>new', 'awaiting_approval>approved', 'awaiting_approval>rejected',
    'approved>assigned', 'assigned>in_progress', 'in_progress>resolved', 'rejected>new'
  ]) then
    raise exception using errcode = 'PT409', message = format(
      'An incident that is %s cannot become %s.', replace(old_status, '_', ' '), replace(p_status, '_', ' '));
  end if;
  update public.incidents set
    status = p_status, updated_at = now(),
    resolution = case when p_status in ('resolved', 'rejected') then p_note end,
    closed_at = case when p_status in ('resolved', 'rejected') then now() end
  where id = p_id;
  perform public.log_incident(p_actor, p_name, p_id, format('Status changed from %s to %s', old_status, p_status)
    || case when coalesce(p_note, '') = '' then '' else ': ' || p_note end, p_request_id);
end $$;

-- The priority of the work, and why. The reported severity is the least it can be.
create function public.priority_for(p_inspection_id text, p_asset_id text, p_severity text) returns jsonb
language plpgsql stable set search_path = '' as $$
declare
  found_score double precision; flagged integer; rule public.priority_rules;
  levels text[] := array['low', 'medium', 'high', 'critical'];
begin
  select score into found_score from public.inspections
  where id = p_inspection_id and is_anomaly and verdict is distinct from 'false_alarm';
  if found_score is not null then
    select count(*) into flagged from public.inspections
    where asset_id = p_asset_id and is_anomaly and verdict is distinct from 'false_alarm'
      and created_at > now() - interval '24 hours';
    flagged := greatest(flagged, 1);  -- the inspection itself, even when it is older
    select * into rule from public.priority_rules r
    where r.min_score <= found_score and r.min_flagged <= flagged
    order by array_position(levels, r.priority) desc, r.id limit 1;
  end if;
  if rule.id is null or array_position(levels, rule.priority) < coalesce(array_position(levels, p_severity), 0) then
    return jsonb_build_object('priority', coalesce(p_severity, 'low'), 'reason', 'The severity of the incident.');
  end if;
  return jsonb_build_object('priority', rule.priority, 'reason', format(
    'Rule "%s": score %s, and %s flagged inspection(s) of this machine in 24 hours.',
    rule.name, to_char(found_score, 'FM0.00'), flagged));
end $$;

-- Incidents ---------------------------------------------------------------------------------------------------

create or replace function public.create_incident(
  p_actor uuid, p_title text, p_asset_id text, p_severity text, p_description text, p_request_id text,
  p_inspection_id text default null, p_approval_id text default null
) returns text
language plpgsql set search_path = '' as $$
declare new_id text; machine text;
begin
  select name into machine from public.assets where id = p_asset_id;
  if not found then
    raise exception using errcode = 'PT404', message = 'That machine does not exist.';
  end if;
  insert into public.incidents (title, asset_id, severity, description, inspection_id, approval_id)
  values (p_title, p_asset_id, p_severity, coalesce(p_description, ''), p_inspection_id, p_approval_id)
  returning id into new_id;
  perform public.log_incident(p_actor, null, new_id, 'Incident created', p_request_id);
  perform public.notify_team(new_id, null, 'Supervisors', format('New incident %s', new_id),
                             format('%s: %s. Severity: %s.', machine, p_title, p_severity));
  return new_id;
end $$;

-- Saves a person's check of a flagged inspection. A confirmed one gets its incident in the same transaction.
create function public.verify_inspection(p_actor uuid, p_id text, p_verdict text, p_request_id text) returns jsonb
language plpgsql set search_path = '' as $$
declare checked public.inspections; machine text; urgency jsonb; new_incident text; made boolean := false;
begin
  select * into checked from public.inspections where id = p_id for update;
  if not found then
    raise exception using errcode = 'PT404', message = 'That inspection does not exist.';
  end if;
  if checked.status <> 'completed' or checked.is_anomaly is not true then
    raise exception using errcode = 'PT409', message = 'Only an inspection that was flagged can be checked.';
  end if;
  if checked.verdict is not null then
    raise exception using errcode = 'PT409', message = 'A person already checked this inspection.';
  end if;
  select id into new_incident from public.incidents where inspection_id = p_id order by created_at limit 1;
  if p_verdict = 'false_alarm' and new_incident is not null then
    raise exception using errcode = 'PT409',
      message = format('This inspection already has incident %s. Reject that incident instead.', new_incident);
  end if;
  update public.inspections set verdict = p_verdict, verified_by = p_actor, verified_at = now() where id = p_id;
  perform public.write_audit(p_actor, case p_verdict when 'confirmed' then 'Detection confirmed'
                                      else 'Detection marked as a false alarm' end, p_id, p_request_id);
  if p_verdict = 'confirmed' and new_incident is null then
    select name into machine from public.assets where id = checked.asset_id;
    urgency := public.priority_for(p_id, checked.asset_id, null);
    new_incident := public.create_incident(
      p_actor, left('Anomaly confirmed: ' || machine, 200), checked.asset_id, urgency ->> 'priority',
      format('Created automatically when a person confirmed %s. Anomaly score: %s.', p_id, to_char(checked.score, 'FM0.00'))
        || chr(10) || 'Severity: ' || (urgency ->> 'reason') || chr(10)
        || 'The model finds what looks unusual. It does not know the cause.', p_request_id, p_id);
    made := true;
  end if;
  return jsonb_build_object('incident_id', new_incident, 'created', made, 'score', checked.score);
end $$;

-- Gives the work to a technician. Without p_technician_id, picks one who is active, has room and has the skill:
-- a specialist before a generalist, then whoever has the fewest open jobs. Returns null when nobody fits.
create function public.assign_technician(
  p_actor uuid, p_name text, p_id text, p_technician_id text, p_request_id text
) returns text
language plpgsql set search_path = '' as $$
declare incident public.incidents; machine public.assets; chosen record;
begin
  perform pg_advisory_xact_lock(7001);  -- one assignment at a time, so nobody gets more jobs than they can take
  select * into incident from public.incidents where id = p_id for update;
  if not found then
    raise exception using errcode = 'PT404', message = 'That incident does not exist.';
  end if;
  if incident.status not in ('approved', 'assigned', 'in_progress') then
    raise exception using errcode = 'PT409', message = 'Only approved work can be given to a technician.';
  end if;
  if incident.technician_id = p_technician_id then
    return p_technician_id;
  end if;
  select * into machine from public.assets where id = incident.asset_id;
  select * into chosen from (
    select t.*, (select count(*) from public.incidents i
                 where i.technician_id = t.id and i.status in ('assigned', 'in_progress')) as open_jobs
    from public.technicians t) t
  where case when p_technician_id is not null then t.id = p_technician_id
        else t.is_active and t.open_jobs < t.max_open and (t.skills = '{}' or machine.category = any (t.skills)) end
  order by (machine.category = any (t.skills)) desc, t.open_jobs, t.id limit 1;
  if p_technician_id is null and chosen.id is null then
    perform public.notify_team(p_id, null, 'Supervisors', format('No technician is free for %s', p_id),
                               format('%s: nobody active with the right skill has room. Choose someone by hand.', machine.name));
    return null;
  end if;
  if chosen.id is null then
    raise exception using errcode = 'PT404', message = 'That technician does not exist.';
  end if;
  if not chosen.is_active or chosen.open_jobs >= chosen.max_open then
    raise exception using errcode = 'PT409', message = format(
      '%s %s.', chosen.name, case when chosen.is_active then 'already has as many open jobs as allowed'
                             else 'is not active' end);
  end if;
  update public.incidents set technician_id = chosen.id, assignee = chosen.name, updated_at = now() where id = p_id;
  perform public.log_incident(p_actor, p_name, p_id, format('Assigned to %s', chosen.name), p_request_id);
  if incident.status = 'approved' then
    perform public.set_incident_status(p_actor, p_name, p_id, 'assigned', null, p_request_id);
  end if;
  perform public.notify_team(p_id, null, chosen.name, format('Work assigned: %s', p_id),
                             format('%s: %s', machine.name, incident.title));
  return chosen.id;
end $$;

-- What a person may change by hand. Approval and assignment have their own steps.
create or replace function public.update_incident(p_actor uuid, p_id text, p_changes jsonb, p_request_id text) returns void
language plpgsql set search_path = '' as $$
declare incident public.incidents; wanted text := p_changes ->> 'status'; note text := nullif(p_changes ->> 'note', '');
begin
  select * into incident from public.incidents where id = p_id for update;
  if not found then
    raise exception using errcode = 'PT404', message = 'That incident does not exist.';
  end if;
  if p_changes ->> 'severity' <> incident.severity then
    if incident.status not in ('new', 'under_investigation') then
      raise exception using errcode = 'PT409', message = 'The severity can only change before a ticket is proposed.';
    end if;
    update public.incidents set severity = p_changes ->> 'severity', updated_at = now() where id = p_id;
    perform public.log_incident(p_actor, null, p_id, format(
      'Severity changed from %s to %s', incident.severity, p_changes ->> 'severity'), p_request_id);
  end if;
  if p_changes ->> 'technician_id' is not null then
    perform public.assign_technician(p_actor, null, p_id, p_changes ->> 'technician_id', p_request_id);
    select * into incident from public.incidents where id = p_id;
  end if;
  if wanted is null or wanted = incident.status then return; end if;
  if wanted in ('awaiting_approval', 'approved', 'assigned')
     or incident.status = 'awaiting_approval' or (wanted = 'new' and incident.status <> 'rejected') then
    raise exception using errcode = 'PT409', message = format(
      'An incident that is %s cannot be set to %s by hand.', replace(incident.status, '_', ' '), replace(wanted, '_', ' '));
  end if;
  if wanted in ('resolved', 'rejected') and note is null then
    raise exception using errcode = 'PT409', message = 'Write a note first: what was done, or why it is rejected.';
  end if;
  if exists (select 1 from public.agent_runs where incident_id = p_id and status = 'running') then
    raise exception using errcode = 'PT409', message = 'The agent is working on this incident. Wait, or cancel its run.';
  end if;
  perform public.set_incident_status(p_actor, null, p_id, wanted, note, p_request_id);
  if wanted = 'resolved' then
    perform public.notify_team(p_id, null, 'Supervisors', format('%s is resolved', p_id), note);
  end if;
end $$;

-- Proposals and approval --------------------------------------------------------------------------------------

-- No ticket is created here. The priority comes from the rules, whoever proposes the ticket.
create function public.file_proposal(
  p_actor uuid, p_name text, p_run_id text, p_id text, p_payload jsonb, p_request_id text
) returns text
language plpgsql set search_path = '' as $$
declare incident public.incidents; urgency jsonb; new_id text;
begin
  select * into incident from public.incidents where id = p_id for update;
  if not found then
    raise exception using errcode = 'PT404', message = 'That incident does not exist.';
  end if;
  urgency := public.priority_for(incident.inspection_id, incident.asset_id, incident.severity);
  insert into public.approvals (run_id, action, payload)
  values (p_run_id, 'create_maintenance_ticket', p_payload || jsonb_build_object(
    'severity', urgency ->> 'priority', 'priority_reason', urgency ->> 'reason'))
  returning id into new_id;
  insert into public.audit_logs (actor_id, actor, action, target_id, request_id)
  values (p_actor, coalesce(p_name, (select name from public.profiles where user_id = p_actor), 'system'),
          'Approval requested', new_id, p_request_id);
  perform public.set_incident_status(p_actor, p_name, p_id, 'awaiting_approval', null, p_request_id);
  return new_id;
end $$;

create or replace function public.request_ticket(p_run_id text, p_payload jsonb) returns text
language plpgsql set search_path = '' as $$
declare run public.agent_runs; new_id text;
begin
  select * into run from public.agent_runs where id = p_run_id for update;
  if run.status is distinct from 'running' then
    raise exception using errcode = 'PT409', message = 'This run was stopped.';
  end if;
  new_id := public.file_proposal(run.started_by, 'Agent', p_run_id, run.incident_id, p_payload, null);
  update public.agent_runs set status = 'waiting_approval', outcome = 'ticket_proposed' where id = p_run_id;
  return new_id;
end $$;

-- A ticket proposed by a person, for when the agent hands over or is not available.
create function public.propose_ticket(p_actor uuid, p_id text, p_description text, p_request_id text) returns text
language plpgsql set search_path = '' as $$
declare incident public.incidents; machine text; new_id text;
begin
  select * into incident from public.incidents where id = p_id for update;
  if not found then
    raise exception using errcode = 'PT404', message = 'That incident does not exist.';
  end if;
  if exists (select 1 from public.agent_runs where incident_id = p_id and status = 'running') then
    raise exception using errcode = 'PT409', message = 'The agent is working on this incident. Wait, or cancel its run.';
  end if;
  select name into machine from public.assets where id = incident.asset_id;
  new_id := public.file_proposal(p_actor, null, null, p_id, jsonb_build_object(
    'title', left('Maintenance: ' || incident.title, 200), 'incident_id', p_id,
    'inspection_id', incident.inspection_id, 'asset_id', incident.asset_id, 'asset_name', machine,
    'description', p_description, 'sources', '[]'::jsonb), p_request_id);
  perform public.notify_team(p_id, null, 'Supervisors', format('Approval needed for %s', p_id), format(
    '%s: a maintenance ticket is proposed and waits for your decision (%s).', machine, new_id));
  return new_id;
end $$;

-- As before, and now an approved ticket is also given to a technician, all in one transaction.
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

  select * into incident from public.incidents where id = request.payload ->> 'incident_id' for update;
  if p_decision = 'approved' then
    if incident.status is distinct from 'awaiting_approval' then
      raise exception using errcode = 'PT409',
        message = 'The incident no longer waits for approval. Reject this request instead.';
    end if;
    insert into public.maintenance_tickets (incident_id, approval_id, title, description, priority)
    values (incident.id, p_id, request.payload ->> 'title', request.payload ->> 'description',
            request.payload ->> 'severity')
    returning id into created_id;
    perform public.write_audit(p_actor, 'Maintenance ticket created', created_id, p_request_id);
    insert into public.incident_events (incident_id, actor, event)
    values (incident.id, actor_name, format('Maintenance ticket %s approved and created', created_id));
    perform public.set_incident_status(p_actor, null, incident.id, 'approved', null, p_request_id);
    if request.run_id is not null then
      perform public.save_step(request.run_id, jsonb_build_object(
        'tool', 'create_maintenance_ticket', 'status', 'completed', 'chosen_by', 'person',
        'why', 'Approved by ' || actor_name, 'input', jsonb_build_object('approval_id', p_id),
        'output', jsonb_build_object('ticket_id', created_id)));
    end if;
    perform public.assign_technician(p_actor, 'Automation', incident.id, null, p_request_id);
  elsif incident.status = 'awaiting_approval' then
    perform public.set_incident_status(p_actor, null, incident.id, 'rejected', p_reason, p_request_id);
    perform public.notify_team(incident.id, request.run_id, 'Supervisors', format('%s was rejected', incident.id), p_reason);
  end if;
  update public.agent_runs
  set status = 'completed', finished_at = now(),
      outcome = case when p_decision = 'approved' then 'ticket_created' else 'ticket_rejected' end
  where id = request.run_id;
  return created_id;
end $$;

-- The agent now moves the incident through the workflow -------------------------------------------------------

drop function public.start_investigation(uuid, text, text);
create function public.start_investigation(
  p_actor uuid, p_incident_id text, p_request_id text, p_trigger text default 'manual'
) returns text
language plpgsql set search_path = '' as $$
declare
  incident public.incidents; new_id text;
  who text := case when p_trigger = 'automation' then 'Automation'
              else coalesce((select name from public.profiles where user_id = p_actor), 'system') end;
begin
  select * into incident from public.incidents where id = p_incident_id for update;
  if not found then
    raise exception using errcode = 'PT404', message = 'That incident does not exist.';
  end if;
  if incident.status = 'resolved' then
    raise exception using errcode = 'PT409', message = 'This incident is already resolved.';
  end if;
  if incident.status = 'rejected' then
    raise exception using errcode = 'PT409', message = 'This incident was rejected. Reopen it first.';
  end if;
  if exists (select 1 from public.maintenance_tickets where incident_id = p_incident_id) then
    raise exception using errcode = 'PT409', message = 'This incident already has a maintenance ticket.';
  end if;
  insert into public.agent_runs (goal, trigger, incident_id, inspection_id, started_by)
  values (left(format('Investigate %s: %s', incident.id, incident.title), 300), p_trigger, incident.id,
          incident.inspection_id, p_actor)
  on conflict (incident_id) where status in ('running', 'waiting_approval') do nothing
  returning id into new_id;
  if new_id is null or incident.status = 'awaiting_approval' then
    raise exception using errcode = 'PT409',
      message = 'This incident is already being investigated, or a proposal for it is waiting for approval.';
  end if;
  if incident.status not in ('new', 'under_investigation') then
    raise exception using errcode = 'PT409', message = 'Work on this incident has already started.';
  end if;
  insert into public.audit_logs (actor_id, actor, action, target_id, request_id)
  values (p_actor, who, 'Investigation started', new_id, p_request_id);
  insert into public.incident_events (incident_id, actor, event)
  values (incident.id, who, format('Investigation %s started', new_id));
  if incident.status = 'new' then
    perform public.set_incident_status(p_actor, who, incident.id, 'under_investigation', null, p_request_id);
  end if;
  return new_id;
end $$;

-- After a run that failed or was cancelled, the incident is new again.
create function public.release_incident(p_actor uuid, p_name text, p_id text, p_note text, p_request_id text) returns void
language plpgsql set search_path = '' as $$
begin
  if exists (select 1 from public.incidents
             where id = p_id and status in ('under_investigation', 'awaiting_approval')) then
    perform public.set_incident_status(p_actor, p_name, p_id, 'new', p_note, p_request_id);
  end if;
end $$;

create or replace function public.update_run(p_id text, p_changes jsonb) returns void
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
  if new_status = 'failed' then
    perform public.release_incident(run.started_by, 'Agent', run.incident_id, format('%s failed', p_id), null);
  end if;
end $$;

create or replace function public.cancel_run(p_actor uuid, p_id text, p_request_id text) returns void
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
  perform public.release_incident(p_actor, null, run.incident_id, format('%s was cancelled', p_id), p_request_id);
end $$;

create or replace function public.fail_runs(p_error text) returns integer
language plpgsql set search_path = '' as $$
declare run record; total integer := 0;
begin
  for run in update public.agent_runs set status = 'failed', error = p_error, finished_at = now()
             where status = 'running' returning id, incident_id, started_by loop
    perform public.release_incident(run.started_by, 'Agent', run.incident_id, format('%s failed', run.id), null);
    total := total + 1;
  end loop;
  return total;
end $$;

-- Automation rules: what each one did -------------------------------------------------------------------------

create function public.record_automation(
  p_rule_id text, p_inspection_id text, p_run_id text, p_status text, p_error text
) returns void
language sql set search_path = '' as $$
  insert into public.automation_runs (rule_id, inspection_id, agent_run_id, status, error)
  values (p_rule_id, p_inspection_id, p_run_id, p_status, p_error)
$$;

-- The technician directory ------------------------------------------------------------------------------------

create function public.technician_list() returns jsonb
language sql stable set search_path = '' as $$
  select coalesce(jsonb_agg(jsonb_build_object(
    'id', t.id, 'name', t.name, 'skills', t.skills, 'max_open', t.max_open, 'is_active', t.is_active,
    'open_jobs', (select count(*) from public.incidents i
                  where i.technician_id = t.id and i.status in ('assigned', 'in_progress'))) order by t.name), '[]')
  from public.technicians t
$$;

-- Adds a technician, or changes the given fields of one.
create function public.save_technician(p_actor uuid, p_id text, p_values jsonb, p_request_id text) returns text
language plpgsql set search_path = '' as $$
declare saved text; new_skills text[];
begin
  if p_values ? 'skills' then
    new_skills := array(select jsonb_array_elements_text(p_values -> 'skills'));
  end if;
  if p_id is null then
    insert into public.technicians (name, skills, max_open)
    values (p_values ->> 'name', coalesce(new_skills, '{}'), coalesce((p_values ->> 'max_open')::integer, 3))
    returning id into saved;
  else
    update public.technicians set
      name = coalesce(p_values ->> 'name', name), skills = coalesce(new_skills, skills),
      max_open = coalesce((p_values ->> 'max_open')::integer, max_open),
      is_active = coalesce((p_values ->> 'is_active')::boolean, is_active)
    where id = p_id returning id into saved;
    if saved is null then
      raise exception using errcode = 'PT404', message = 'That technician does not exist.';
    end if;
  end if;
  perform public.write_audit(p_actor, case when p_id is null then 'Technician added' else 'Technician changed' end,
                             saved, p_request_id);
  return saved;
exception when unique_violation then
  raise exception using errcode = 'PT409', message = 'A technician with that name already exists.';
end $$;

-- The dashboard, with the new statuses ------------------------------------------------------------------------

create or replace function public.dashboard_summary() returns jsonb
language sql stable set search_path = '' as $$
  with recent as (
    select (created_at at time zone 'UTC')::date as day, coalesce(is_anomaly, false) as flagged
    from public.inspections
    where status = 'completed'
      and (created_at at time zone 'UTC')::date > (now() at time zone 'UTC')::date - 14
  ), active as (
    select severity, status from public.incidents where status not in ('resolved', 'rejected')
  )
  select jsonb_build_object(
    'machines', (select count(*) from public.assets where is_active),
    'active_incidents', (select count(*) from active),
    'resolved_incidents', (select count(*) from public.incidents where status = 'resolved'),
    'pending_maintenance', (select count(*) from active where status in ('approved', 'assigned')),
    'anomalies', (select count(*) from recent where flagged),
    'severity', (select coalesce(jsonb_object_agg(severity, n), '{}') from (
        select severity, count(*) as n from active group by severity) s),
    'daily', (select coalesce(jsonb_agg(d order by d.date), '[]') from (
        select day as date, count(*) filter (where not flagged) as normal,
               count(*) filter (where flagged) as anomalous
        from recent group by day) d),
    'activity', (select coalesce(jsonb_agg(a order by a.created_at desc), '[]') from (
        select created_at, actor, action, target_id from public.audit_logs
        order by created_at desc, id desc limit 6) a)
  )
$$;

-- Only the backend may use the new parts ----------------------------------------------------------------------

alter table public.technicians enable row level security;
alter table public.priority_rules enable row level security;
revoke all on public.technicians, public.priority_rules from anon, authenticated;
revoke all on sequence public.technician_seq from anon, authenticated;
grant all on public.technicians, public.priority_rules to service_role;
grant all on sequence public.technician_seq to service_role;
revoke execute on function public.log_incident, public.notify_team, public.set_incident_status, public.priority_for,
  public.verify_inspection, public.assign_technician, public.file_proposal, public.propose_ticket,
  public.start_investigation, public.release_incident, public.record_automation, public.technician_list,
  public.save_technician from public, anon, authenticated;
grant execute on function public.log_incident, public.notify_team, public.set_incident_status, public.priority_for,
  public.verify_inspection, public.assign_technician, public.file_proposal, public.propose_ticket,
  public.start_investigation, public.release_incident, public.record_automation, public.technician_list,
  public.save_technician to service_role;

commit;

notify pgrst, 'reload schema';

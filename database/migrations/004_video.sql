-- VisionOps AI database, version 4: video inspection.
-- Run once in Supabase, after 003: SQL Editor > New query > paste everything > Run.
-- It either finishes completely or changes nothing.

begin;

-- Regions, distance and similar facts about one checked frame
alter table public.inspection_frames add column latency_ms integer;
alter table public.inspection_frames add column details jsonb not null default '{}';

-- A video takes longer than one request, so its row is saved first and filled in by the steps below.
create function public.start_video(
  p_actor uuid, p_asset_id text, p_model_version_id bigint, p_details jsonb, p_request_id text
) returns text
language plpgsql set search_path = '' as $$
declare new_id text;
begin
  insert into public.inspections (asset_id, model_version_id, created_by, source, status, details)
  values (p_asset_id, p_model_version_id, p_actor, 'video', 'processing', p_details)
  returning id into new_id;
  perform public.write_audit(p_actor, 'Video inspection started', new_id, p_request_id);
  return new_id;
end $$;

create function public.save_frame(p_id text, p_frame jsonb) returns void
language sql set search_path = '' as $$
  insert into public.inspection_frames (inspection_id, timestamp_ms, score, is_anomaly, heatmap_path, latency_ms, details)
  select p_id, timestamp_ms, score, is_anomaly, heatmap_path, latency_ms, details
  from jsonb_populate_record(null::public.inspection_frames, p_frame)
$$;

-- Saves the summary, the incident (if the user's conditions were met) and the audit entries together.
create function public.finish_video(
  p_actor uuid, p_id text, p_result jsonb, p_incident jsonb, p_request_id text
) returns text
language plpgsql set search_path = '' as $$
declare machine text; new_incident text;
begin
  update public.inspections as i set
    status = 'completed', score = r.score, threshold = r.threshold, is_anomaly = r.is_anomaly,
    heatmap_path = r.heatmap_path, latency_ms = r.latency_ms, details = i.details || r.details
  from jsonb_populate_record(null::public.inspections, p_result) r
  where i.id = p_id and i.status = 'processing'
  returning i.asset_id into machine;
  if machine is null then
    raise exception using errcode = 'PT409', message = 'This video inspection is no longer running.';
  end if;
  perform public.write_audit(p_actor, 'Inspection completed', p_id, p_request_id);
  if jsonb_typeof(p_incident) = 'object' then
    new_incident := public.create_incident(
      p_actor, p_incident ->> 'title', machine, p_incident ->> 'severity', p_incident ->> 'description',
      p_request_id, p_id);
    update public.inspections set details = details || jsonb_build_object('incident_id', new_incident)
    where id = p_id;
  end if;
  return new_incident;
end $$;

-- Marks one video as failed. Without an ID: every unfinished one, because a restart stops them all.
create function public.fail_videos(p_error text, p_id text default null) returns integer
language plpgsql set search_path = '' as $$
declare total integer;
begin
  update public.inspections set status = 'failed', error = p_error
  where source = 'video' and status = 'processing' and (p_id is null or id = p_id);
  get diagnostics total = row_count;
  return total;
end $$;

revoke execute on function public.start_video, public.save_frame, public.finish_video, public.fail_videos
  from public, anon, authenticated;
grant execute on function public.start_video, public.save_frame, public.finish_video, public.fail_videos
  to service_role;

commit;

notify pgrst, 'reload schema';

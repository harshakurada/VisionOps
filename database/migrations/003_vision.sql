-- VisionOps AI database, version 3: anomaly detection results.
-- Run once in Supabase, after 002: SQL Editor > New query > paste everything > Run.
-- It either finishes completely or changes nothing.

begin;

-- Distance, regions and similar facts about one inspection
alter table public.inspections add column details jsonb not null default '{}';
alter table public.experiments add constraint one_result_per_setup unique (dataset, category, method, seed);
alter table public.model_versions add constraint one_row_per_weights_file unique (weights_path);

-- Private bucket for inspected photos and heatmaps. Only the backend's secret key can open it
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('inspections', 'inspections', false, 5242880, '{image/jpeg}') on conflict (id) do nothing;

-- Stores measured results and makes their fitted models the active ones. Loading again updates them.
create function public.load_results(p_actor uuid, p_results jsonb, p_run text, p_request_id text) returns integer
language plpgsql set search_path = '' as $$
declare item jsonb; new_experiment bigint; total integer := 0;
begin
  for item in select * from jsonb_array_elements(p_results) loop
    insert into public.experiments as e (dataset, category, method, seed, config, metrics, commit_sha)
    values (item ->> 'dataset', item ->> 'category', item ->> 'method', (item ->> 'seed')::integer,
            item -> 'config', item -> 'metrics', item ->> 'commit_sha')
    on conflict (dataset, category, method, seed) do update set
      config = excluded.config, metrics = excluded.metrics, commit_sha = excluded.commit_sha, created_at = now()
    returning e.id into new_experiment;
    if jsonb_typeof(item -> 'model') = 'object' then
      update public.model_versions set is_active = false
      where category = item ->> 'category' and is_active;
      insert into public.model_versions (experiment_id, method, category, threshold, weights_path, is_active)
      values (new_experiment, item ->> 'method', item ->> 'category',
              (item -> 'model' ->> 'threshold')::double precision, item -> 'model' ->> 'weights_path', true)
      on conflict (weights_path) do update set
        experiment_id = excluded.experiment_id, threshold = excluded.threshold, is_active = true;
    end if;
    total := total + 1;
  end loop;
  perform public.write_audit(p_actor, 'Model results loaded', p_run, p_request_id);
  return total;
end $$;

-- Saves a finished inspection and its audit entry together
create function public.save_inspection(p_actor uuid, p_inspection jsonb, p_request_id text) returns text
language plpgsql set search_path = '' as $$
declare new_id text;
begin
  insert into public.inspections (asset_id, model_version_id, created_by, source, status, file_path, score,
                                  threshold, is_anomaly, heatmap_path, latency_ms, details)
  select asset_id, model_version_id, p_actor, source, 'completed', file_path, score,
         threshold, is_anomaly, heatmap_path, latency_ms, details
  from jsonb_populate_record(null::public.inspections, p_inspection)
  returning id into new_id;
  perform public.write_audit(p_actor, 'Inspection completed', new_id, p_request_id);
  return new_id;
end $$;

revoke execute on function public.load_results, public.save_inspection from public, anon, authenticated;
grant execute on function public.load_results, public.save_inspection to service_role;

commit;

notify pgrst, 'reload schema';

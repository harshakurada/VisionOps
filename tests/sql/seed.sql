insert into auth.users (id, email, raw_user_meta_data) values
  ('00000000-0000-0000-0000-00000000000b', 'engineer@example.test', '{"full_name": "Test Engineer"}'),
  ('00000000-0000-0000-0000-00000000000c', 'operator@example.test', '{}');
update public.profiles set role = 'engineer' where name = 'Test Engineer';
insert into public.assets (id, name, category) values ('AST-9001', 'Test machine', 'bottle');
insert into public.inspections (id, asset_id, source, status, score, threshold, is_anomaly, created_by) values
  ('INS-9001', 'AST-9001', 'image', 'completed', 0.9, 0.5, true, '00000000-0000-0000-0000-00000000000c'),
  ('INS-9002', 'AST-9001', 'image', 'completed', 0.1, 0.5, false, '00000000-0000-0000-0000-00000000000c');
insert into public.agent_runs (id, goal, status) values ('RUN-9001', 'Test goal', 'waiting_approval');
insert into public.agent_steps (run_id, step_no, tool, status) values
  ('RUN-9001', 2, 'propose_incident', 'waiting_approval'), ('RUN-9001', 1, 'get_inspection', 'completed');
insert into public.approvals (id, run_id, action, payload) values
  ('APR-9001', 'RUN-9001', 'create_incident',
   '{"title": "Proposed", "asset_id": "AST-9001", "severity": "high", "description": "d", "inspection_id": "INS-9001"}'),
  ('APR-9002', 'RUN-9001', 'create_incident', '{"title": "Other", "asset_id": "AST-9001", "severity": "low"}'),
  ('APR-9003', 'RUN-9001', 'create_incident', '{"title": "Bad", "asset_id": "AST-0000", "severity": "low"}');
insert into public.experiments (dataset, category, method, seed, metrics) values
  ('TEST', 'bottle', 'test', 0, '{"image_auroc": 0.5}');

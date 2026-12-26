-- Incidents as they were before version 7, so the tests can check that the upgrade keeps their meaning.
insert into public.assets (id, name, category) values ('AST-8001', 'Older machine', 'grid');
insert into public.incidents (id, title, asset_id, severity, status, assignee) values
  ('INC-8001', 'Open', 'AST-8001', 'low', 'open', null),
  ('INC-8002', 'Waiting', 'AST-8001', 'low', 'open', null),
  ('INC-8003', 'Running', 'AST-8001', 'low', 'open', null),
  ('INC-8004', 'Scheduled with a ticket', 'AST-8001', 'low', 'scheduled', 'Asha'),
  ('INC-8005', 'Scheduled without one', 'AST-8001', 'low', 'scheduled', null),
  ('INC-8006', 'Being worked on', 'AST-8001', 'low', 'in_progress', null),
  ('INC-8007', 'Done', 'AST-8001', 'low', 'resolved', null);
insert into public.agent_runs (id, goal, incident_id, status) values
  ('RUN-8002', 'g', 'INC-8002', 'waiting_approval'), ('RUN-8003', 'g', 'INC-8003', 'running');
insert into public.approvals (id, run_id, action, status, payload) values
  ('APR-8002', 'RUN-8002', 'create_maintenance_ticket', 'pending', '{"incident_id": "INC-8002"}'),
  ('APR-8004', null, 'create_maintenance_ticket', 'approved', '{"incident_id": "INC-8004"}');
insert into public.maintenance_tickets (id, incident_id, approval_id, title, description, priority) values
  ('TKT-8004', 'INC-8004', 'APR-8004', 't', 'd', 'low');
insert into public.inspections (id, asset_id, source, status, score, is_anomaly, details, created_at) values
  ('INS-8001', 'AST-8001', 'image', 'completed', 0.8, true, '{"regions": [
    {"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4, "area": 0.05, "score": 0.8},
    {"x": 0.5, "y": 0.5, "width": 0.1, "height": 0.1, "area": 0.01, "score": 0.6}]}', now() - interval '60 days'),
  ('INS-8002', 'AST-8001', 'video', 'completed', 0.7, true, '{"events": [
    {"start_ms": 1000, "end_ms": 3000, "peak_ms": 2000, "peak_score": 0.7, "frames": 3}]}', now() - interval '60 days'),
  ('INS-8003', 'AST-8001', 'image', 'completed', 0.6, true, '{}', now() - interval '60 days'),
  ('INS-8004', 'AST-8001', 'image', 'completed', 0.1, false, '{}', now() - interval '60 days');

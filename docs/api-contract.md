# API contract used by the frontend

The backend provides these replies. Base path: `/api/v1`. Every request carries `Authorization: Bearer <Supabase access token>`.

## Conventions

- Lists: `{"items": [...]}`
- Times: ISO 8601 in UTC, such as `2026-12-15T10:30:00+00:00`
- Errors: `{"error": {"code": "...", "message": "...", "request_id": "..."}}`. The message is shown to the user.
- Error status: 401 not signed in, 403 not allowed, 404 not found or not yours, 409 not possible now, 413 too large, 422 invalid input, 503 a service is not available
- Inspections, their pictures, frames and anomalies: operators only get their own. See [security.md](security.md)
- `heatmap_url`: a path below the base path that needs the same login, or `null`

## Reads

On the dashboard, `daily` and `anomalies` cover the last 14 days. `severity` counts unresolved incidents only.

| Endpoint | Fields used |
| --- | --- |
| `GET /dashboard/summary` | `machines`, `active_incidents`, `anomalies`, `pending_maintenance`, `resolved_incidents`, `severity` (name to count), `daily` (`date`, `normal`, `anomalous`), `activity` (audit entries) |
| `GET /analytics` | `start`, `end`, `asset_ids`, `limit`, `truncated` (kinds of record that reached the limit), `own_inspections_only`, and five lists: `inspections`, `incidents` (with `ticket_at`, `assigned_at`, `started_at`, `closed_at`), `agent_runs`, `automation_runs`, `approvals`. Filters: `start` and `end` (UTC dates, at most 366 days, the last 30 by default) and `asset_id` (repeat it for up to 20 machines) |
| `GET /assets` | `id`, `name`, `category`, `location` |
| `GET /inspections` | `id`, `created_at`, `asset_id`, `asset_name`, `source`, `status`, `score`, `threshold`, `is_anomaly`, `verdict` (`confirmed`, `false_alarm` or `null`), `heatmap_url` |
| `GET /anomalies` | `id`, `inspection_id`, `asset_id`, `asset_name`, `kind` (`region`, `moment` or `whole`), `score`, `x`, `y`, `width`, `height`, `area`, `start_ms`, `end_ms`, `verdict`, `created_at`. Filters: `inspection_id`, `asset_id` |
| `GET /inspections/{id}` | the same, plus `latency_ms`, `details` (`distance`, `distance_threshold`, `above_normal`, `normal_images`, `regions`) and `model` (`method`, `category`, `dataset`, `metrics`). Each region has `x`, `y`, `width`, `height`, `area` as shares of the image, and `score`. |
| `GET /inspections/{id}/frames` | for videos, per checked frame: `timestamp_ms`, `score`, `is_anomaly`, `latency_ms`, `has_picture`, `details` (as for a photo, plus `truth` for replay videos) |
| `GET /inspections/{id}/frames/{ms}/file` | A JPEG heatmap. Only flagged frames have one |
| `GET /videos` | replay videos: `id`, `category`, `title`, `credit`, `seconds`, `segments` (`start_ms`, `end_ms`, `is_anomaly`, `defect_type`) |
| `GET /videos/{id}/file` | An MP4 |
| `GET /inspections/{id}/file` | A JPEG. `view` is `original` or `heatmap` |
| `GET /models` | the active model of each category: `method`, `category`, `dataset`, `metrics` |
| `GET /documents` | `id`, `title`, `license`, `pages`, `passages`, `status`, `error`, `created_at` |
| `GET /conversations` | your own: `id`, `title`, `created_at` |
| `GET /conversations/{id}` | `messages`: `role`, `content`, `model`, `created_at`, and for answers `details`, with the same fields as a reply of `POST /assistant/ask` |
| `GET /agent/runs` | `id`, `goal`, `status` (`running`, `waiting_approval`, `completed`, `failed` or `cancelled`), `outcome` (`ticket_proposed`, `ticket_created`, `ticket_rejected` or `person_needed`), `incident_id`, `created_at` |
| `GET /agent/runs/{id}` | the same, plus `report` (`findings`, `recommendations`, `safety`, `missing`, `removed`, `evidence`, `gaps`, `sources`), `steps` (`step_no`, `tool`, `status`, `input`, `output`, `chosen_by`, `why`, `latency_ms`), `approvals`, `error`, `model`, `tokens_used`, `finished_at` |
| `GET /notifications` | `id`, `run_id`, `incident_id`, `recipient`, `title`, `message`, `created_at` |
| `GET /approvals` | `id`, `action`, `status`, `run_id`, `created_at`, `payload` (`title`, `severity`, `priority_reason`, `asset_name`, `incident_id`, `inspection_id`, `description`, `sources`) |
| `GET /incidents` | `id`, `title`, `severity`, `status`, `asset_name`, `created_at` |
| `GET /incidents/{id}` | the same, plus `description`, `inspection_id`, `technician_id`, `assignee`, `resolution`, `closed_at`, `events` (`created_at`, `actor`, `event`) and `tickets` (`id`, `title`, `description`, `priority`, `approval_id`) |
| `GET /automations` | `id`, `name`, `trigger`, `min_score`, `action`, `is_enabled` |
| `GET /automations/{id}/runs` | `created_at`, `inspection_id`, `agent_run_id`, `status` (`started` or `skipped`), `error` |
| `GET /technicians` | `id`, `name`, `skills`, `max_open`, `is_active`, `open_jobs` |
| `GET /priority-rules` | `name`, `priority`, `min_score`, `min_flagged` |
| `GET /experiments` | `dataset`, `method`, `category`, `seed`, `commit_sha`, and any measured metric, such as `image_auroc`, `image_precision`, `image_recall`, `image_f1`, `pixel_auroc`, `pixel_aupro`, `latency_ms` |
| `GET /audit-logs` | `created_at`, `actor`, `action`, `target_id` (admin) |
| `GET /users` | `id`, `name`, `role`, `is_active`, `created_at` (admin) |
| `GET /backup` | A ZIP with the records and the SQL files that restore them (admin). See [deployment.md](deployment.md) |
| `GET /datasets` | `id`, `name`, `license`, `license_url`, `source_url`, `citation`, `summary`, `prepared_at` |
| `GET /datasets/{id}/stats` | `category`, `split`, `label`, `defect_type`, `images` |
| `GET /datasets/{id}/images` | `total`, and per image `id`, `category`, `path`, `filename`, `split`, `official_split`, `label`, `defect_type`, `mask_share`, `width`, `height`, `bytes`, `sha256`, `problems`. Filters: `category`, `split`, `label`, `defect_type`, `limit`, `offset` |
| `GET /dataset-images/{id}/file` | A JPEG. `view` is `original`, `mask` or `overlay`; `size` is the longest side |

## Writes

| Endpoint | Sends |
| --- | --- |
| `POST /assets` | `name`, `category`, `location` (admin) |
| `POST /datasets/{id}/load` | nothing (admin). Copies the pipeline's records into the database. |
| `POST /incidents` | `title`, `asset_id`, `severity`, `description` |
| `PATCH /incidents/{id}` | any of `status` (`new`, `under_investigation`, `in_progress`, `resolved`, `rejected`), `severity`, `technician_id`, and `note`, which resolving and rejecting need |
| `POST /incidents/{id}/proposal` | `description`. Asks for approval of a ticket written by a person. Returns `approval_id`. |
| `POST /inspections/{id}/verdict` | `verdict` (`confirmed` or `false_alarm`). Returns `incident_id`, and `run_id` if a rule started the agent. |
| `POST /technicians` | `name`, `skills`, `max_open` (admin) |
| `PATCH /users/{id}` | any of `name`, `role` (`operator`, `engineer`, `admin`), `is_active` (admin). Not your own role or access |
| `PATCH /technicians/{id}` | any of `name`, `skills`, `max_open`, `is_active` (admin) |
| `POST /approvals/{id}/decision` | `decision` (`approved` or `rejected`), `reason`. Returns `created_id`, the ticket or incident it created. |
| `POST /automations` | `name`, `trigger`, `min_score`, `action`, `is_enabled` |
| `PATCH /automations/{id}` | `is_enabled` |
| `POST /inspections/image` | form: `file`, `asset_id`, `source` (`image` or `webcam`). Returns the saved inspection plus `heatmap` (base64 JPEG). |
| `POST /dataset-images/{id}/inspect` | nothing. Checks a public test image without saving. Adds `truth` (`is_anomaly`, `defect_type`, `has_mask`). |
| `POST /experiments/import` | nothing (admin). Loads the newest measured results and makes their models active. |
| `POST /inspections/video` | form: `asset_id`, and `file` or `video_id`. Optional: `every_seconds` (0.5 to 10), `create_incident`, `min_score`, `min_frames`, `severity`. Returns `id` and `status` straight away. Follow it with `GET /inspections/{id}`: for videos, `details` has `planned`, `clip`, `rule`, `events`, `processing_ms` and `incident_id`. |
| `POST /inspections/check` | form: `file`, `asset_id`. Checks one live camera frame. Nothing is saved. |
| `POST /documents` | form: `file` (PDF, up to 30 MB and 600 pages), `title`, `license`. Returns `id` and `status` straight away. Follow it with `GET /documents`. |
| `DELETE /documents/{id}` | nothing (admin) |
| `POST /search` | `query`, optional `document_id` and `limit`. Returns `items`: `title`, `page`, `content`, `similarity`. Uses no language model. |
| `POST /assistant/ask` | `question`, optional `conversation_id` and `asset_id`. Returns `answer` (plain text), `conversation_id`, `model`, `answered` (`yes`, `partly` or `no`), `statements` (`text`, `sources`), `missing`, `removed`, `notes`, `searched_for`, `machine` and `citations` (`number`, `kind`, `id`, `title`, `page`, `text`). |
| `POST /system/checks/{part}` | nothing (admin). Really uses one service: `database`, `storage`, `vision`, `knowledge`, `language_model`, `agent` or `automation`. Returns `part`, `state` (`working`, `attention` or `failed`), `detail`, `milliseconds`, `checked_at`. |
| `POST /agent/runs` | `incident_id`. Returns `id` straight away. Follow it with `GET /agent/runs/{id}`. |
| `POST /agent/runs/{id}/cancel` | nothing. Also withdraws a waiting approval. |

## Allowed values

- Severity: `low`, `medium`, `high`, `critical`
- Incident status: `new`, `under_investigation`, `awaiting_approval`, `approved`, `assigned`, `in_progress`, `resolved`, `rejected`

Lists return the newest 500 records, and `GET /analytics` the newest 5000 of each kind. `GET /health` needs no login. `GET /me` returns `id`, `name` and `role`.

The frontend checks input for convenience only. The backend checks everything again, including roles. See setup.md for who can do what.

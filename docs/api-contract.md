# API contract used by the frontend

The backend provides these replies. Base path: `/api/v1`. Every request carries `Authorization: Bearer <Supabase access token>`.

## Conventions

- Lists: `{"items": [...]}`
- Times: ISO 8601 in UTC, such as `2026-12-15T10:30:00+00:00`
- Errors: `{"error": {"code": "...", "message": "...", "request_id": "..."}}`. The message is shown to the user.
- `heatmap_url`: a path below the base path that needs the same login, or `null`

## Reads

On the dashboard, `daily` and `anomalies` cover the last 14 days. `severity` counts unresolved incidents only.

| Endpoint | Fields used |
| --- | --- |
| `GET /dashboard/summary` | `machines`, `active_incidents`, `anomalies`, `pending_maintenance`, `resolved_incidents`, `severity` (name to count), `daily` (`date`, `normal`, `anomalous`), `activity` (audit entries) |
| `GET /assets` | `id`, `name`, `category`, `location` |
| `GET /inspections` | `id`, `created_at`, `asset_id`, `asset_name`, `source`, `status`, `score`, `threshold`, `is_anomaly`, `heatmap_url` |
| `GET /inspections/{id}` | the same, plus `latency_ms`, `details` (`distance`, `distance_threshold`, `above_normal`, `normal_images`, `regions`) and `model` (`method`, `category`, `dataset`, `metrics`). Each region has `x`, `y`, `width`, `height`, `area` as shares of the image, and `score`. |
| `GET /inspections/{id}/file` | A JPEG. `view` is `original` or `heatmap` |
| `GET /models` | the active model of each category: `method`, `category`, `dataset`, `metrics` |
| `GET /documents` | `id`, `title`, `license`, `pages`, `status`, `created_at` |
| `GET /agent/runs` | `id`, `goal`, `status`, `created_at` |
| `GET /agent/runs/{id}` | the same, plus `steps` (`step_no`, `tool`, `status`) |
| `GET /approvals` | `id`, `action`, `status`, `run_id`, `created_at`, `payload` (`title`, `severity`, `asset_name`, `inspection_id`, `description`) |
| `GET /incidents` | `id`, `title`, `severity`, `status`, `asset_name`, `created_at` |
| `GET /incidents/{id}` | the same, plus `description`, `inspection_id`, `assignee`, `events` (`created_at`, `actor`, `event`) |
| `GET /automations` | `id`, `name`, `trigger`, `min_score`, `action`, `is_enabled` |
| `GET /automations/{id}/runs` | `created_at`, `inspection_id`, `status` |
| `GET /experiments` | `dataset`, `method`, `category`, `seed`, `commit_sha`, and any measured metric, such as `image_auroc`, `image_precision`, `image_recall`, `image_f1`, `pixel_auroc`, `pixel_aupro`, `latency_ms` |
| `GET /audit-logs` | `created_at`, `actor`, `action`, `target_id` |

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
| `PATCH /incidents/{id}` | `status`, `severity`, `assignee` |
| `POST /approvals/{id}/decision` | `decision` (`approved` or `rejected`), `reason` |
| `POST /automations` | `name`, `trigger`, `min_score`, `action`, `is_enabled` |
| `PATCH /automations/{id}` | `is_enabled` |
| `POST /inspections/image` | form: `file`, `asset_id`, `source` (`image` or `webcam`). Returns the saved inspection plus `heatmap` (base64 JPEG). |
| `POST /dataset-images/{id}/inspect` | nothing. Checks a public test image without saving. Adds `truth` (`is_anomaly`, `defect_type`, `has_mask`). |
| `POST /experiments/import` | nothing (admin). Loads the newest measured results and makes their models active. |
| `POST /inspections/video` | form: `file`, `asset_id`. Returns `id` and `status` straight away. |
| `POST /documents` | form: `file`, `title`, `license` |
| `POST /assistant/ask` | `question`, `conversation_id`. Returns `answer`, `conversation_id`, `citations` (`title`, `page`). |
| `POST /agent/runs` | `goal`, `inspection_id` |

## Allowed values

- Severity: `low`, `medium`, `high`, `critical`
- Incident status: `open`, `scheduled`, `in_progress`, `resolved`

Lists return the newest 500 records. `GET /health` needs no login. `GET /me` returns `id`, `name` and `role`.

The frontend checks input for convenience only. The backend checks everything again, including roles. See setup.md for who can do what.

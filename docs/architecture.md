# VisionOps AI: technical architecture

Approved 2026-12-15. This is the target design; [decisions.md](decisions.md) records later changes. See the README for what is built so far.

The module numbers below are from the original plan. The frontend was built first; login, the database and the API follow (see decision 7).

## System architecture
```
 YOU (browser, webcam)
        |
        v  HTTPS
 +-----------------------------------------------+
 | STREAMLIT COMMUNITY CLOUD, one app            |
 |                                               |
 |  FRONTEND: Streamlit, 14 screens              |
 |        |  local HTTP + your login token       |
 |        v                                      |      +------------------+
 |  BACKEND API: FastAPI                         |----->| Groq hosted LLM  |
 |  login, roles, validation, audit              |      +------------------+
 |  +--------+ +-------+ +-------+ +-------+     |
 |  | Vision | | RAG   | | Agent | | Rules |     |
 |  +--------+ +-------+ +-------+ +-------+     |
 +-----------------------------------------------+
     |                          |
     v                          v
 +--------------------------+  +-------------------------------+
 | SUPABASE                 |  | GITHUB RELEASE                |
 | Postgres + pgvector      |  | fitted models, results,       |
 | Login, private files     |  | dataset previews              |
 +--------------------------+  +-------------------------------+
                                        ^
                                        |
                               +-------------------------------+
                               | GITHUB ACTIONS                |
                               | tests; fitting and evaluation |
                               | on MVTec AD and VisA          |
                               +-------------------------------+
```

## Service boundaries
- **Frontend:** shows data and collects input. It never calls the database or Groq itself.
- **Backend API:** the only entry point. Checks login, role and input, then calls the other modules.
- **Vision:** image in; score, heatmap and timing out. Knows nothing about users or tickets.
- **NLP/RAG:** splits documents, creates embeddings, searches, answers with citations.
- **Agent:** chooses tools and logs each step. Cannot write data without an approval.
- **Database:** permanent storage. Only the backend holds the key that can write to it.
- These are separate code folders inside one app. The API has its own address setting, so it can move to its own server later.

## Module dependencies
```
 M1 Foundation
  |-- M2 Anomaly research --> M3 Visual Inspection + Analysis
  |                             |--> M4 Video + Webcam
  |                             |--> M6 Incidents + Approvals --+
  |-- M5 Knowledge Center + AI Assistant -----------------------+
                                                                v
                                               M7 Agent Control Center
                                                                v
                                               M8 Automation Center
                                                                v
                                  M9 Dashboard, Analytics, Audit screens
                                                                v
                                        M10 Full evaluation + hardening
```
M6 also needs M1. M7 needs M3, M5 and M6.

## Technology decisions
- **Streamlit over React:** one language, and webcam snapshots are built in. Cost: less design control.
- **FastAPI:** typed input checks and automatic API documentation.
- **Backend inside the Streamlit app:** Modal's free credit for our account is $1 a month, Render's free server has 512 MB of memory, and Hugging Face Docker Spaces need a paid plan. See decision 23.
- **Supabase:** Postgres, login, files and vector search in one free account.
- **pgvector over FAISS/ChromaDB:** the app's disk is wiped when it restarts, so a separate index would have to be saved and reloaded. pgvector keeps text, embeddings and citations in one database.
- **Custom tool loop over LangGraph:** we need about six tools, a step limit and an approval pause. A small loop is easier to test and explain.
- **PatchCore as main model:** pretrained features plus a memory of normal samples, so no long training. PaDiM is the baseline.
- **bge-small embeddings:** small enough for CPU, so searches use none of the LLM quota.
- **Groq behind an adapter:** the provider can change without touching the agent or RAG code.

## What can run inside Claude Artifacts
- **Can:** a research summary page, an architecture explainer, a Claude chat demo, small saved records.
- **Cannot:** PyTorch, FastAPI, webcam access, or direct calls to Supabase or Groq.
- **Decision:** the product runs outside Artifacts. We use them only for shareable pages showing real results.

## What needs external hosting
- Streamlit Community Cloud: screens, API, vision model, embeddings.
- Supabase: database, login, files.
- Groq: language model. GitHub: code, tests, experiments, published models.

## Database schema
This is a summary; `database/migrations/` is the exact definition. "->" means a link to another table.

**People and equipment**
- `profiles`: user_id -> login user, full_name, role (operator / engineer / admin)
- `assets`: name, category, location, is_active

**Vision**
- `model_versions`: method, category, dataset, threshold, weights_path, experiment_id -> experiments, is_active
- `inspections`: asset_id, model_version_id, created_by, source, status, file_path, score, is_anomaly, heatmap_path, latency_ms, error
- `inspection_frames`: inspection_id, timestamp_ms, score, is_anomaly, heatmap_path

**Knowledge**
- `documents`: title, source_url, license, file_path, status, uploaded_by
- `document_chunks`: document_id, page, chunk_index, content, embedding vector(384)
- `conversations`: user_id, title
- `messages`: conversation_id, role, content, cited_chunk_ids, model, tokens_used

**Agent and approvals**
- `agent_runs`: goal, trigger, inspection_id, status, started_by, finished_at
- `agent_steps`: run_id, step_no, tool, input_json, output_json, status, latency_ms
- `approvals`: run_id, action, payload_json, status, reviewer_id, reason, decided_at

**Operations**
- `incidents`: title, description, severity, status, asset_id, inspection_id, approval_id, technician_id, assignee, resolution, closed_at
- `technicians`: name, skills, max_open, is_active
- `priority_rules`: name, priority, min_score, min_flagged
- `incident_events`: incident_id, actor, event
- `automation_rules`: name, trigger, min_score, action, is_enabled
- `automation_runs`: rule_id, inspection_id, agent_run_id, status, error

**Evidence**
- `experiments`: dataset, category, method, seed, config_json, metrics_json, notebook_url, commit_sha
- `audit_logs`: actor_id, actor, action, target_id, request_id

**Rules**
- Row-level security is on for every table, with no direct browser access.
- `audit_logs` is append-only: a database trigger blocks edits and deletes.
- Images, heatmaps and documents sit in private buckets, opened through short-lived links.

## API endpoints (prefix `/api/v1`)
**System**
- `GET /health`: no login
- `GET /me`
- `GET /dashboard/summary`

**Assets and models**
- `GET /assets`; `POST /assets` (admin)
- `GET /models`; `POST /models/{id}/activate` (admin)

**Inspection**
- `POST /inspections/image`: photo or webcam snapshot, result returned directly
- `POST /inspections/video`: returns a job ID, because a video takes too long for one request
- `GET /inspections`, `GET /inspections/{id}`, `GET /inspections/{id}/frames`

**Knowledge and assistant**
- `GET /documents`, `GET /documents/{id}`
- `POST /documents` (engineer), `DELETE /documents/{id}` (admin)
- `POST /search`: passages only, no LLM
- `POST /assistant/ask`: answer with page citations, or "not found in the documents"
- `GET /conversations`, `GET /conversations/{id}`

**Agent and approvals**
- `GET /agent/runs`, `POST /agent/runs`, `GET /agent/runs/{id}`, `POST /agent/runs/{id}/cancel`
- `GET /approvals`; `POST /approvals/{id}/decision` (engineer or admin)

**Incidents and automation**
- `GET /incidents`, `POST /incidents`, `GET /incidents/{id}`, `PATCH /incidents/{id}`
- `GET /automations`; `POST /automations`, `PATCH /automations/{id}` (admin)
- `GET /automations/{id}/runs`

**Research and audit**
- `GET /experiments`; `POST /experiments/import` (admin, from a notebook results file)
- `GET /audit-logs` (admin)

Errors share one format: code, message and request ID. Limits: images 10 MB, videos 50 MB and 60 seconds.

## Login and API keys
- You log in with email and password through Supabase, which returns a short-lived token.
- Streamlit keeps it in the session and sends it with each request. Refreshing the page may mean logging in again.
- FastAPI verifies the token, then looks up the role in `profiles`. The frontend's word is never trusted.
- **Streamlit secrets:** Supabase URL, publishable key and secret key, Groq key. They stay on the server.
- **GitHub secrets:** none.
- The Supabase secret key bypasses row-level security, so every endpoint also has its own role check and test.
- Paste keys straight into those dashboards, **never into this chat or the repo**. A leaked key gets revoked and replaced.

## Data flow
1. **Inspection:** photo -> checks -> file saved -> model -> score and heatmap saved -> audit entry -> screen.
2. **Document:** PDF -> text by page -> chunks -> embeddings -> database.
3. **Question:** question -> embedding -> top passages -> LLM -> citations checked -> answer.
4. **Anomaly to ticket:** anomaly -> matching rule -> agent run -> reads inspection and manuals -> proposes ticket -> **you approve or reject** -> ticket created -> audit entry.
5. **Research:** GitHub Actions run -> results file and fitted models in a release -> import -> Analytics screen and active model.

Agent tools: get inspection, inspection history, search manuals, list incidents, propose incident, propose incident update. Maximum 8 steps a run. Text inside documents is treated as data, never as instructions.

## Free-tier limits and what we do about them
- **Streamlit:** up to about 2.7 GB of memory (its figures are from 2024). Sleeps after 12 hours without visits. Open it before a demo.
- **GitHub:** standard machines are free for public repositories.
- **Supabase:** 500 MB database, 1 GB files, 50 MB per upload. May pause after a quiet week. We store compressed heatmaps and delete old test files.
- **Groq:** at about 3K tokens a call, 200K tokens allows roughly 65 calls a day, or about 13 agent runs of 5 calls.
- **Effect on evaluation:** RAG and agent tests must be spread over several days. The fallback is an open model on Kaggle, reported as a separate model.
- **Kaggle:** reported at about 30 GPU hours a week; your account shows the real figure.

## Estimated cost
- **Expected: $0 a month.**
- Every service is used on its free plan, without a payment card.

## Cloud setup (your part, all in the browser)
1. **Supabase:** create a project. Note its URL and publishable key; keep the secret key private.
2. **Groq:** create an API key and check your Limits page.
3. **Streamlit Community Cloud:** sign in with GitHub, then add the keys. Steps: [setup.md](setup.md).

## Repository layout
```
frontend/        Streamlit screens and API client
backend/         FastAPI routes, auth, audit
  rag/  agent/  automation/
vision/          model service
database/        SQL migrations
tests/           unit and API tests
docs/            architecture, decisions, project diary
.github/         test and deploy workflows
```

## Module 0 check
- All 12 screens have an API and a data source.
- Hosting limits were read from official docs, except Kaggle's quota, which is third-party.
- Memory and speed of the hosted app are measured by `tests/test_hosting.py`.

## Sources
- [Streamlit limits](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app), [Streamlit camera](https://docs.streamlit.io/develop/api-reference/widgets/st.camera_input)
- [Groq limits](https://console.groq.com/docs/rate-limits), [Groq tool use](https://console.groq.com/docs/tool-use)
- [Supabase pricing](https://supabase.com/pricing), [keys](https://supabase.com/docs/guides/api/api-keys), [pgvector](https://supabase.com/docs/guides/database/extensions/pgvector), [upload limits](https://supabase.com/docs/guides/storage/uploads/file-limits)
- [Render free tier](https://render.com/docs/free), [Hugging Face Spaces](https://huggingface.co/docs/hub/en/spaces-overview)
- [Kaggle quota, third-party](https://aicreditmart.com/ai-credits-providers/kaggle-free-gpu-tpu-30-hours-week-access-guide-2026/)

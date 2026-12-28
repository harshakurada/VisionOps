# VisionOps AI

An agentic, multimodal platform for industrial inspection and maintenance. Final-year AIML project.

It combines anomaly detection on product images, answers grounded in maintenance manuals, and an agent that proposes maintenance tickets for a person to approve.

## Status

| Part | State |
| --- | --- |
| Architecture | Done: [docs/architecture.md](docs/architecture.md) |
| Frontend, 14 screens | Built and connected to the backend. Shows labelled sample data without secrets |
| Backend API, database, login, users | Built and tested. [Setup](docs/setup.md), [API](docs/api-contract.md), [security](docs/security.md) |
| Datasets (MVTec AD, VisA) | Pipeline and Datasets page built: [docs/datasets.md](docs/datasets.md) |
| Anomaly detection (PatchCore, PaDiM) | Built: [method](docs/vision-model.md), [measured results](docs/model-report.md) |
| Video and webcam inspection | Built: [how it works](docs/video.md), [measured results](docs/video-report.md) |
| Manuals, semantic search, assistant | Built: [how it works](docs/knowledge.md), [measured search results](docs/search-report.md) |
| Incident investigation agent | Built: [how it works](docs/agent.md). Its quality with the real language model is not measured yet |
| Maintenance workflow, technicians, automation rules | Built: [how it works](docs/workflow.md) |
| Analytics dashboard and reports | Built |
| Integration, system check, backups | Built: [deployment, recovery and limits](docs/deployment.md). The live test is recorded there |

Without its secrets, the app shows made-up records whose IDs start with `SAMPLE`. Buttons that need a model are turned off, and model metrics are never sampled.

## Try it without installing anything

1. Sign in at [share.streamlit.io](https://share.streamlit.io) with the GitHub account that owns this repository.
2. Choose **Create app**, then deploy from GitHub.
3. Set the repository to `harshakurada/VisionOps`, the branch to `main`, and the main file to `frontend/app.py`.
4. Under **Advanced settings**, choose Python 3.12 or newer, then deploy.

No secrets are needed for the sample-data preview.

## Connect the backend

Follow [docs/setup.md](docs/setup.md). Once the secrets are set, the app asks for sign-in and uses the API described in [docs/api-contract.md](docs/api-contract.md).

The backend runs inside the Streamlit app. Keep its keys in Streamlit's secrets, never in this repository.

## Code layout

```
frontend/app.py               navigation, theme, sidebar
frontend/views/               one file per screen
frontend/visionops/
  components.py               shared interface parts
  charts.py                   shared charts
  auth.py                     sign-in
  data/provider.py            chooses sample data or the API
  data/sample.py              sample records
  data/api.py                 API client
backend/visionops_api/        login checks, routes, database and file access
backend/release.json          where the published models are, with their fingerprints
backend/visionops_data/       dataset index, checks, preprocessing, report
backend/fit.py                prepares the datasets, then fits and evaluates the models on GitHub's machines
backend/make_videos.py        makes and checks the replay videos on GitHub's machines
backend/visionops_knowledge/  PDF reading, passages, embeddings
backend/evaluate_search.py    measures the manual search on GitHub's machines
backend/visionops_vision/     detectors, metrics, heatmaps, live inspection, video reading
database/migrations/          database setup scripts, run in number order
tests/                        automated tests
docs/                         architecture, API contract, decisions, diary
```

Screens never call a service directly. They ask `get_provider()`, so connecting the backend needs no screen changes.

## Tests

GitHub Actions runs the tests on every push. The backend tests need Postgres and PostgREST, which the workflow starts. The frontend tests open all 14 screens in each preview state (sample data, slow loading, empty, error) and check the main actions and the API client.

```
pip install -r frontend/requirements.txt pytest
pytest tests/test_frontend.py
```

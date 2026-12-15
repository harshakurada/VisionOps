# VisionOps AI

An agentic, multimodal platform for industrial inspection and maintenance. Final-year AIML project.

It will combine anomaly detection on product images, answers grounded in maintenance manuals, and an agent that proposes maintenance tickets for a person to approve.

## Status

| Part | State |
| --- | --- |
| Architecture | Done: [docs/architecture.md](docs/architecture.md) |
| Frontend, 12 screens | Working prototype with labelled sample data |
| Backend API, database, login | Not built yet |
| Anomaly detection model | Not built yet. No model results exist so far. |
| RAG assistant, agent, automation | Not built yet |

Until the backend is connected, the app shows made-up records whose IDs start with `SAMPLE`. Buttons that need a model are turned off, and model metrics are never sampled.

## Try it without installing anything

1. Sign in at [share.streamlit.io](https://share.streamlit.io) with the GitHub account that owns this repository.
2. Choose **Create app**, then deploy from GitHub.
3. Set the repository to `harshakurada/VisionOps`, the branch to `main`, and the main file to `frontend/app.py`.
4. Under **Advanced settings**, choose Python 3.12 or newer, then deploy.

No secrets are needed for the sample-data preview.

## Connect the backend later

In the Streamlit app settings, open **Secrets** and add the three names listed in [.streamlit/secrets.toml.example](.streamlit/secrets.toml.example). Once `VISIONOPS_API_URL` is set, the app asks for sign-in and uses the API described in [docs/api-contract.md](docs/api-contract.md).

Never put the Supabase secret key or the Groq key in Streamlit. They belong to the backend.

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
tests/                        automated tests
docs/                         architecture, API contract, decisions, diary
```

Screens never call a service directly. They ask `get_provider()`, so connecting the backend needs no screen changes.

## Tests

GitHub Actions runs the tests on every push. They open all 12 screens in each preview state (sample data, slow loading, empty, error) and check the main actions and the API client.

```
pip install -r frontend/requirements.txt pytest
pytest tests
```

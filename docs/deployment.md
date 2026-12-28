# Deployment

Everything runs in the cloud and is used in a browser. Nothing is installed on a laptop, and no model is downloaded to one.

## Addresses

| What | Address |
| --- | --- |
| Application | Not recorded yet. It is the `https://....streamlit.app` address shown in Streamlit Community Cloud |
| Backend | None of its own. FastAPI runs inside the application's server and only that server can reach it (`127.0.0.1`). See decision 23 |
| Database, sign-in, files | Your Supabase project. Browsers never use it directly |
| Models and dataset previews | A GitHub release of this repository |

## Live test status

**The deployed application has not been verified as a whole yet.** It is verified when every row below has a date.

| Check on the live address | Result |
| --- | --- |
| The address opens and asks for sign-in | Not checked yet |
| **Users and API > System check**: 7 of 7 services working | Not checked yet |
| One defect from photo to resolved incident | Not checked yet |
| All 14 screens open without an error | Not checked yet |
| Sign-in and an inspection from another laptop | Not checked yet |

The same steps pass in the automated tests (`tests/test_workflow.py`), where Supabase's sign-in and storage and the language model are imitated.

## How the parts are connected

| Part | Where it runs | Used through |
| --- | --- | --- |
| 14 screens | Streamlit Community Cloud | The browser |
| Backend API | The same server | `ApiProvider`, over local HTTP with the user's token |
| Vision models (PatchCore) | The same server, on the processor | `LazyInspector`, loaded at the first inspection |
| Manual search (bge-small) and assistant | The same server; answers from Groq | `Embedder`, pgvector, `Groq` |
| Agent and automation rules | The same server, in the background | `AgentWorker`, `Automation` |
| Records and pictures | Supabase | `Database`, `FileStore` |

## Deploy from nothing

1. Follow [setup.md](setup.md), steps 2 and 3, to create the database and your account.
2. Sign in at [share.streamlit.io](https://share.streamlit.io) with the GitHub account that owns the repository. Click **Create app** and deploy from GitHub.
3. Repository `harshakurada/VisionOps`, branch `main`, main file `frontend/app.py`.
4. Under **Advanced settings**, choose Python 3.12, 3.13 or 3.14 (all three are tested) and paste the secrets below. Deploy.
5. Follow setup.md, steps 5 to 7, to load the datasets, the models and a manual.
6. Open **Users and API > System check** and click **Check all services**.

## Update the running app

1. Changes go to a branch. GitHub runs the tests on every push.
2. Download a backup if the change touches the database, and run its new script in Supabase first.
3. Merge into `main` when the tests are green. Streamlit fetches it by itself.
4. In Streamlit, click the three dots next to the app and **Reboot**, so that the backend loads the new code.
5. Run the system check.

**Undo an update:** on GitHub, open the merged pull request or commit and choose **Revert**, then reboot the app. Database scripts are not undone by this.

## Environment variables

Set these in Streamlit under **Settings > Secrets**. An environment variable with the same name wins over a secret.

| Name | Needed | What it is | Secret |
| --- | --- | --- | --- |
| `SUPABASE_URL` | Yes | Address of the project, `https://....supabase.co` | No |
| `SUPABASE_PUBLISHABLE_KEY` | Yes | Used only for signing in. Opens no table | No |
| `SUPABASE_SECRET_KEY` | Yes | The backend's key to the database and files. Without it the app shows sample data | **Yes** |
| `GROQ_API_KEY` | For the assistant and the agent | Language model. Without it everything else still works | **Yes** |
| `VISIONOPS_API_URL` | No | Address of a separate backend. Ignored while `SUPABASE_SECRET_KEY` is set | No |

Only the tests use `DATABASE_URL` and `POSTGREST_URL`. GitHub sets `GITHUB_SHA` and `GITHUB_REPOSITORY` by itself.

## Credentials

| Key | Where to get it | If it leaks |
| --- | --- | --- |
| Supabase address and both keys | Supabase > **Settings > API Keys** | Create a new secret key there, put it in Streamlit's secrets, reboot, then delete the old one |
| Groq | [console.groq.com/keys](https://console.groq.com/keys) > **Create API Key** | Create a new one, replace it in the secrets, reboot, delete the old one |

Never put a secret key in the repository, a chat, a screenshot or a message.

## Backup

| What | How it is kept | How often |
| --- | --- | --- |
| Records | **Users and API > System check > Prepare backup**, then download the ZIP and keep it somewhere private | Weekly, and before every database script or review |
| Code, scripts, documents | GitHub | Every push |
| Models, results, dataset previews | GitHub release. The **Fit models** workflow can make them again | Not needed |
| Secrets | Not backed up. Make new ones | - |

**Not in the backup:** inspection photos and heatmaps, assistant conversations (private, even from admins), passwords, and the text of manuals. Keep your own copies of the PDF manuals.

## Recovery

| Problem | What to do |
| --- | --- |
| The app sleeps | Open the address and click the button to wake it |
| The app shows an error or hangs | Streamlit > three dots > **Reboot**. Work that was running is marked as failed and can be started again. Waiting approvals are kept |
| "The database could not be reached" | The free Supabase project may be paused. Open its dashboard and click **Restore** or **Resume**, wait, then run the system check |
| A new version is broken | Revert it on GitHub, then reboot |
| Groq is down or its limit is used up | Inspections, incidents, search and tickets written by hand still work. Try again later |
| The Supabase project is lost | Make a new project and follow `README.txt` in the newest backup |

The restore is tested on every push: a backup is restored into a second, empty database and compared row by row (`test_a_backup_can_be_restored_into_a_new_project`). It has not been tried on a second real Supabase project.

## Before a demo

1. An hour before, open the app, sign in and run the system check. It also loads the models, so the first inspection is quick.
2. Try the address and the sign-in on the laptop you will use.
3. Have a screen recording of the whole workflow and a downloaded analytics report, in case the internet fails.
4. Avoid long agent tests on the same day, so that Groq's free limit is not used up.

## Limitations

- **Free plans.** The app sleeps after 12 hours without visits, Supabase may pause after a quiet week, and Groq limits the calls per minute and day. Figures are in [architecture.md](architecture.md).
- **One small server.** About 2.7 GB of memory and no graphics card. Inspections run one at a time, and so do investigations, so many users at once will wait.
- **The server's disk is wiped at a restart.** Models are downloaded again when first needed, and running videos and investigations stop.
- **No backend address for other programs.** The API can only be used by this app. It can be moved to its own server later through `VISIONOPS_API_URL`.
- **No automatic backups and no copy of the photos.** An admin has to download the backup.
- **No monitoring.** Nobody is told when the app is down. The system check only runs when an admin clicks it.
- **Refreshing the page signs you out.**
- **Models only know the 27 dataset categories**, and technicians are simulated. See [vision-model.md](vision-model.md).
- **The quality of the agent and of the assistant's answers with the real language model has not been measured.** The system check only shows that Groq answers.

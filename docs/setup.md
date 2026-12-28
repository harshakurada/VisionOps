# Setup guide

Everything happens in the browser. Never put a secret key in this repository or in a chat.

## 1. Accounts

- **Supabase** for the database, login and private files.
- **Streamlit Community Cloud** for the app. The backend runs inside it, so no other server is needed.

## 2. Create the database

1. Open [database/migrations/001_initial.sql](../database/migrations/001_initial.sql) and click **Copy raw file**.
2. In Supabase, open **SQL Editor**, start a new query, paste, and click **Run**.
3. You should see "Success. No rows returned".

Run it only once. If it fails, nothing is changed, so it is safe to fix the cause and run it again.

Then do the same with each later script, in number order. [002_datasets.sql](../database/migrations/002_datasets.sql) adds the dataset tables. [003_vision.sql](../database/migrations/003_vision.sql) adds model results and a private bucket for inspected photos. [004_video.sql](../database/migrations/004_video.sql) adds video inspection. [005_knowledge.sql](../database/migrations/005_knowledge.sql) adds manuals, search and the assistant. [006_agent.sql](../database/migrations/006_agent.sql) adds the investigation agent and maintenance tickets. [007_workflow.sql](../database/migrations/007_workflow.sql) adds the maintenance workflow, technicians and priority rules. [008_access.sql](../database/migrations/008_access.sql) adds the anomalies table and user accounts.

## 3. Create your login

1. In Supabase, open **Authentication**, then the sign-in settings, and turn off **Allow new users to sign up**. Only people you add can then get in.
2. Open **Authentication > Users > Add user > Create new user**.
3. Enter an email and a new password, and keep **Auto Confirm User** on.

The first account becomes the admin. Later accounts start as operators. An admin changes roles in the app, under **Users and API**.

## 4. Connect the app

In the Streamlit app, open **Settings > Secrets** and paste this with your own values:

```toml
SUPABASE_URL = "https://YOUR-PROJECT.supabase.co"
SUPABASE_PUBLISHABLE_KEY = "sb_publishable_..."
SUPABASE_SECRET_KEY = "sb_secret_..."
GROQ_API_KEY = "gsk_..."
```

The secret key is in Supabase under **Settings > API Keys**. It is used only on the server, never in a visitor's browser. Paste it only into Streamlit's secrets, then reboot the app. If `VISIONOPS_API_URL` is still there, it is ignored.

## 5. Load the datasets

In the app, open **Datasets** and click **Load MVTec AD records** and **Load VisA records**. This needs the admin account.

## 6. Load the anomaly models

1. Open **Analytics and Research** and click **Load latest results**. This needs the admin account.
2. Open **Visual Inspection**, choose **Use a dataset test image**, and click **Run inspection**. The first one is slower, because the model has to be downloaded.

The **Fit models** workflow on GitHub publishes the models. It only has to run again when the method changes.

## 7. Turn on the assistant

1. Sign in at [console.groq.com/keys](https://console.groq.com/keys), click **Create API Key** and copy the key. The free plan needs no payment card.
2. In Streamlit's secrets, add the line `GROQ_API_KEY = "..."` with your key, save, and reboot the app.
3. Open **Knowledge Center** and add a PDF manual you are allowed to use. Wait until its status is **Ready**.
4. Open **AI Assistant** and ask a question.

## Roles

| Action | Operator | Engineer | Admin |
| --- | --- | --- | --- |
| View pages, run inspections, confirm detections, report incidents | Yes | Yes | Yes |
| See inspections and their pictures | Own only | All | All |
| Update incidents, propose tickets, decide approvals, assign technicians, add documents, start agent runs | No | Yes | Yes |
| Add machines, change the technician directory, delete documents, load datasets and models, manage rules and users, view audit logs, check the system, download backups | No | No | Yes |

## Deployment

Every push runs the tests. Streamlit updates the app from `main` by itself, so check that the tests are green before merging. After a backend change, reboot the app from its menu so it loads the new code.

Everything else about hosting, backups, recovery and limits is in [deployment.md](deployment.md).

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

Then do the same with each later script, in number order. [002_datasets.sql](../database/migrations/002_datasets.sql) adds the dataset tables. [003_vision.sql](../database/migrations/003_vision.sql) adds model results and a private bucket for inspected photos. [004_video.sql](../database/migrations/004_video.sql) adds video inspection.

## 3. Create your login

1. In Supabase, open **Authentication**, then the sign-in settings, and turn off **Allow new users to sign up**. Only people you add can then get in.
2. Open **Authentication > Users > Add user > Create new user**.
3. Enter an email and a new password, and keep **Auto Confirm User** on.

The first account becomes the admin. Later accounts start as operators. To change a role, run this in the SQL Editor with the right name:

```sql
update public.profiles set role = 'engineer' where name = 'their-name';
```

## 4. Connect the app

In the Streamlit app, open **Settings > Secrets** and paste this with your own values:

```toml
SUPABASE_URL = "https://YOUR-PROJECT.supabase.co"
SUPABASE_PUBLISHABLE_KEY = "sb_publishable_..."
SUPABASE_SECRET_KEY = "sb_secret_..."
```

The secret key is in Supabase under **Settings > API Keys**. It is used only on the server, never in a visitor's browser. Paste it only into Streamlit's secrets, then reboot the app. If `VISIONOPS_API_URL` is still there, it is ignored.

## 5. Load the datasets

In the app, open **Datasets** and click **Load MVTec AD records** and **Load VisA records**. This needs the admin account.

## 6. Load the anomaly models

1. Open **Analytics and Research** and click **Load latest results**. This needs the admin account.
2. Open **Visual Inspection**, choose **Use a dataset test image**, and click **Run inspection**. The first one is slower, because the model has to be downloaded.

The **Fit models** workflow on GitHub publishes the models. It only has to run again when the method changes.

## Roles

| Action | Operator | Engineer | Admin |
| --- | --- | --- | --- |
| View pages, run inspections, report incidents | Yes | Yes | Yes |
| Update incidents, decide approvals, add documents, start agent runs | No | Yes | Yes |
| Add machines, load datasets and models, manage rules, view audit logs | No | No | Yes |

## Deployment

Every push runs the tests. Streamlit updates the app from `main` by itself, so check that the tests are green before merging. After a backend change, reboot the app from its menu so it loads the new code.

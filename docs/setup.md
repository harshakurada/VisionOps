# Setup guide

Everything happens in the browser. Never put a secret key in this repository or in a chat.

## 1. Accounts and codes

- **Modal** secret named `visionops`, with `SUPABASE_URL` and `SUPABASE_SECRET_KEY`.
- **GitHub** repository secrets `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET`.

## 2. Create the database

1. Open [database/migrations/001_initial.sql](../database/migrations/001_initial.sql) and click **Copy raw file**.
2. In Supabase, open **SQL Editor**, start a new query, paste, and click **Run**.
3. You should see "Success. No rows returned".

Run it only once. If it fails, nothing is changed, so it is safe to fix the cause and run it again.

Then do the same with each later script, in number order. [002_datasets.sql](../database/migrations/002_datasets.sql) adds the dataset tables.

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
VISIONOPS_API_URL = "https://harshakurada--visionops-api.us-east.modal.run/api/v1"
SUPABASE_URL = "https://YOUR-PROJECT.supabase.co"
SUPABASE_PUBLISHABLE_KEY = "sb_publishable_..."
```

## 5. Load the datasets

1. The **Prepare datasets** workflow on GitHub runs by itself when the pipeline changes. It must finish once.
2. In the app, open **Datasets** and click **Load MVTec AD records** and **Load VisA records**. This needs the admin account.

## 6. Load the anomaly models

1. In Supabase, run [003_vision.sql](../database/migrations/003_vision.sql) the same way as the earlier scripts.
2. The **Fit models** workflow on GitHub must have finished once. Its fitted models and `results.json` must then be copied to the host that runs the backend. This step is not automated yet.
3. In the app, open **Analytics and Research** and click **Load latest results**. This needs the admin account.
4. Open **Visual Inspection**, choose **Use a dataset test image**, and click **Run inspection**.

## Roles

| Action | Operator | Engineer | Admin |
| --- | --- | --- | --- |
| View pages, run inspections, report incidents | Yes | Yes | Yes |
| Update incidents, decide approvals, add documents, start agent runs | No | Yes | Yes |
| Add machines, load datasets and models, manage rules, view audit logs | No | No | Yes |

## Deployment

Every push to `main` runs the tests. If they pass, GitHub Actions deploys the backend to Modal and checks that it answers.

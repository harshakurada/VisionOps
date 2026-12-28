# Security

## Who can see what

| Data | Who can read it |
| --- | --- |
| Assistant conversations | Only the person who started them, not even an admin |
| Inspections, photos, heatmaps, video frames, anomalies | The person who made them, engineers and admins |
| Incidents, tickets, investigations, approvals, notifications | Every signed-in user, because a team works on them |
| Manuals, datasets, model results | Every signed-in user |
| Audit log, user list, system check, backups | Admins |

A backup holds names, incidents and the audit log, so it must be kept private. It never holds conversations or passwords. Each download is written to the audit log.

Asking for someone else's inspection gives "not found", so it does not even show that it exists. The assistant uses the same limit, so it cannot tell an operator what the pages hide.

**Shared work records can quote an inspection.** Once an incident exists, its description and the agent's report give facts from inspections of that machine, such as the score. The pictures stay protected.

## How it is enforced

1. **Sign-in.** Supabase checks the password. The backend verifies the signature, issuer, audience and expiry of the token on every request.
2. **Role.** The backend reads the role from the database on every request, never from the browser. A changed role or a turned-off account works from the next click.
3. **Database.** Row-level security is on for every table, with no rules for browsers. The public key opens nothing. Only the backend's secret key does.
4. **History.** The audit log refuses changes and deletes.

## Keys

- The Supabase secret key and the Groq key are only in Streamlit's secrets. They are never sent to a browser or written to a log.
- The repository is public and holds no keys. Its whole history was searched for them on 2026-12-21.
- If a key leaks: make a new one, put it in Streamlit's secrets, and delete the old one.

## Input checks

| Input | Checks |
| --- | --- |
| Photos | Up to 10 MB and 50 megapixels, at least 64 pixels a side, really opened as PNG, JPEG, BMP or WebP. The file name and type are not trusted |
| Videos | Up to 50 MB and 60 seconds, really decoded. Deleted after the check |
| Manuals | Up to 30 MB and 600 pages, really opened as PDF. Only the text is kept |
| Everything else | Typed and limited in length. Unknown fields are refused. IDs must match a strict pattern |

## Errors

Every error has the same form, with a message for people and a request ID. Unexpected errors are logged on the server and answered with a general message, so no internal detail reaches the browser.

## Tests

The integration tests run the API against a real PostgreSQL. They check that every endpoint needs a sign-in, that every endpoint refuses the wrong role, that one operator cannot reach another's inspections in any way, and that every endpoint is documented.

## Limits

- Supabase itself is imitated in the tests. The database is real.
- The backend's key can read everything, so the checks in the backend matter most. That is why each endpoint is tested.
- There is no limit on how many requests a signed-in user can make. Sign-in attempts are limited by Supabase.
- Refreshing the page means signing in again, because the sign-in is only kept in the page's session.
- Passwords are reset in the Supabase dashboard. There is no second factor.

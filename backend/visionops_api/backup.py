"""A backup of the records as a ZIP, with SQL files that put them into a new, empty Supabase project.

Left out on purpose: assistant conversations, which are private even from admins; passwords, which Supabase keeps;
and what can be loaded again (datasets, manuals) or is written by the database itself (anomalies).
"""
import io
import json
import secrets
from datetime import datetime
from zipfile import ZIP_DEFLATED, ZipFile

PAGE = 1000  # Supabase sends at most this many rows at a time
STATEMENT, FILE = 200_000, 600_000  # characters, so that Supabase's SQL editor can take each file

# In the order the links between them need. The second value is the order of the rows.
TABLES = [("assets", "id"), ("experiments", "id"), ("model_versions", "id"), ("technicians", "id"),
          ("priority_rules", "id"), ("inspections", "id"), ("inspection_frames", "inspection_id,timestamp_ms"),
          ("agent_runs", "id"), ("approvals", "id"), ("incidents", "id"), ("agent_steps", "run_id,step_no"),
          ("incident_events", "id"), ("maintenance_tickets", "id"), ("automation_rules", "id"),
          ("automation_runs", "id"), ("notifications", "id"), ("audit_logs", "id")]
LISTED = [("profiles", "user_id"), ("documents", "id")]  # saved for reference, not restored by the SQL
PEOPLE = {"created_by", "verified_by", "started_by", "reviewer_id"}  # links to accounts, which may not exist there
CODES = {"asset_seq": "assets", "inspection_seq": "inspections", "run_seq": "agent_runs", "approval_seq": "approvals",
         "incident_seq": "incidents", "rule_seq": "automation_rules", "ticket_seq": "maintenance_tickets",
         "technician_seq": "technicians"}
NUMBERED = ["experiments", "model_versions", "priority_rules", "incident_events", "automation_runs", "notifications",
            "audit_logs"]

GUIDE = """VisionOps backup, made {when} (UTC)

Keep this file private: it holds names, incidents and the audit log.

To restore into a NEW Supabase project (never into one that is in use):
1. Run every script in database/migrations, in number order, in the SQL Editor.
2. Run restore-01.sql, then the other restore files in number order. Do this before you make any account.
   If one fails, nothing of that file is saved. Fix the cause and run it again. Running a file twice is safe.
3. Make the accounts in Supabase (Authentication > Users). The first one becomes the admin.
   profiles.json lists the old names and roles. Set the roles in the app, under Users and API.
4. Put the new project's address and keys into Streamlit's secrets and reboot the app.
5. In the app: load both datasets on the Datasets page, and add the manuals again. documents.json lists them.

Not in this backup: inspection photos and heatmaps, assistant conversations, passwords, and the manuals' text.

Rows:
{rows}
"""


def read(db, table: str, order: str) -> list[dict]:
    rows: list[dict] = []
    while True:
        found = db.select(table, select="*", order=order, limit=PAGE, offset=len(rows))
        rows += found
        if len(found) < PAGE:
            return rows


def quoted(rows: list[dict]) -> str:
    """The rows as an SQL text that nothing inside them can end."""
    text = json.dumps(rows, ensure_ascii=False)
    while (tag := f"$b{secrets.token_hex(6)}$") in text:
        pass
    return f"{tag}{text}{tag}"


def chunks(rows: list[dict]):
    part, size = [], 0
    for row in rows:
        length = len(json.dumps(row, ensure_ascii=False))
        if part and size + length > STATEMENT:
            yield part
            part, size = [], 0
        part.append(row)
        size += length
    if part:
        yield part


def insert(table: str, rows: list[dict]) -> str:
    columns = list(rows[0])
    values = ", ".join(
        f"(select p.user_id from public.profiles p where p.user_id = r.{c})" if c in PEOPLE else
        "null" if (table, c) == ("agent_runs", "incident_id") else  # its incident comes later, see below
        f'r."{c}"' for c in columns)
    names = ", ".join(f'"{c}"' for c in columns)
    # A new project already has the first technicians, so an admin's changes to them are put back
    clash = ("(id) do update set name = excluded.name, skills = excluded.skills, max_open = excluded.max_open, "
             "is_active = excluded.is_active, created_at = excluded.created_at where not exists (select 1 from public.audit_logs)"
             if table == "technicians" else "do nothing")
    return (f"insert into public.{table} ({names}) overriding system value select {values}\n"
            f"from json_populate_recordset(null::public.{table}, {quoted(rows)}) r on conflict {clash};\n")


def statements(data: dict[str, list[dict]]):
    for table, _ in TABLES:
        for part in chunks(data[table]):
            yield insert(table, part)
        if table == "incidents":
            links = [{"id": r["id"], "incident_id": r["incident_id"]} for r in data["agent_runs"] if r["incident_id"]]
            for part in chunks(links):
                yield ("update public.agent_runs a set incident_id = r.incident_id\n"
                       f"from json_populate_recordset(null::public.agent_runs, {quoted(part)}) r\n"
                       "where a.id = r.id and a.incident_id is null;\n")
    # New records must get numbers after the restored ones
    for sequence, table in CODES.items():
        yield (f"select setval('public.{sequence}', greatest((select last_value from public.{sequence}), "
               f"(select max(substring(id from '[0-9]+$')::bigint) from public.{table})));\n")
    for table in NUMBERED:
        yield (f"select setval(pg_get_serial_sequence('public.{table}', 'id'), "
               f"greatest((select max(id) from public.{table}), 1));\n")


def restore_files(data: dict[str, list[dict]]) -> list[str]:
    files, current = [], ""
    for statement in statements(data):
        if current and len(current) + len(statement) > FILE:
            files.append(current)
            current = ""
        current += statement
    files.append(current)
    return [f"begin;\n{text}commit;\n" for text in files]


def build(db, when: datetime) -> bytes:
    # Children first, so that a record added meanwhile can never be missing the one it belongs to
    data = {table: read(db, table, order) for table, order in [*LISTED, *reversed(TABLES)]}
    out = io.BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as pack:
        rows = "\n".join(f"  {table}: {len(data[table])}" for table, _ in [*TABLES, *LISTED])
        pack.writestr("README.txt", GUIDE.format(when=when.strftime("%Y-%m-%d %H:%M"), rows=rows))
        for number, text in enumerate(restore_files(data), 1):
            pack.writestr(f"restore-{number:02}.sql", text)
        for table, found in data.items():
            pack.writestr(f"{table}.json", json.dumps(found, ensure_ascii=False, indent=1))
    return out.getvalue()

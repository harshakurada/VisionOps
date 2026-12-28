"""Users and API: who may use the app, what each role can do, the backend's endpoints, and the system check."""
from datetime import datetime, timezone

import streamlit as st

from visionops.components import act, download_csv, empty_state, load, needs_backend, page_header, section, table
from visionops.config import ROLES, label
from visionops.data import ApiError, get_provider

YES, NO = "Yes", "No"
PARTS = {"database": "Database", "storage": "Picture storage", "vision": "Vision models", "knowledge": "Manual search",
         "language_model": "Language model", "agent": "Investigation agent", "automation": "Automation rules"}
STATES = {"working": "Working", "attention": "Needs setup", "failed": "Not working"}
ABILITIES = [
    ("Run inspections, confirm defects, report incidents, ask the assistant", YES, YES, YES),
    ("See inspections and their pictures", "Own only", "All", "All"),
    ("Read assistant conversations", "Own only", "Own only", "Own only"),
    ("See incidents, tickets, investigations and approvals", YES, YES, YES),
    ("Start the agent, propose and approve tickets, assign work, add manuals", NO, YES, YES),
    ("Manage machines, technicians, rules, datasets and users, delete manuals", NO, NO, YES),
    ("Read the audit log, check the system, download backups", NO, NO, YES),
]

provider = get_provider()
page_header("Users and API", "Who may use VisionOps, what they can do, and how the backend is organised.")
people_tab, roles_tab, api_tab, system_tab = st.tabs(["Users", "Roles", "API", "System check"])

with roles_tab:
    table([dict(zip(("what", *ROLES), row)) for row in ABILITIES],
          {"what": "Action", **{role: label(role) for role in ROLES}}, "roles")
    st.caption("The backend checks the role on every request. Hiding a button would not be protection.")

with api_tab:
    st.caption("Every endpoint except `/health` needs a sign-in. The backend runs inside this app and cannot be reached "
               "from the internet.")
    if provider.live:
        endpoints = load(provider.api_endpoints, "api", "Loading the endpoints")
        st.metric("Endpoints", len(endpoints))
        table(endpoints, {"method": "Method", "path": "Path", "what": "What it does"}, "endpoints")
    else:
        empty_state("Not connected", "The list comes from the running backend.", ":material/api:")
        needs_backend("The backend")

with system_tab:
    with st.container(border=True):
        section("Is everything connected?", "Uses each service for real: saves a picture, inspects a test image, "
                "searches, and asks the language model one short question. No records are changed.")
        st.caption("Only an admin can do this. The first check after a restart can take a minute or two, because the "
                   "models are downloaded.")
        needs_backend("The backend")
        if st.button("Check all services", type="primary", icon=":material/fact_check:", disabled=not provider.live):
            found = []
            with st.status("Checking", expanded=True) as progress:
                for part, name in PARTS.items():
                    progress.update(label=f"Checking: {name}")
                    try:
                        found.append(provider.check_system(part))
                    except ApiError as error:
                        found.append({"part": part, "state": "failed", "detail": str(error), "milliseconds": None,
                                      "checked_at": datetime.now(timezone.utc).isoformat()})
                progress.update(label="Finished", state="complete", expanded=False)
            st.session_state.system_checks = found
        if checks := st.session_state.get("system_checks"):
            working = sum(c["state"] == "working" for c in checks)
            show = st.success if working == len(checks) else st.warning
            show(f"{working} of {len(checks)} services are working.")
            rows = [{**c, "name": PARTS[c["part"]], "result": STATES[c["state"]]} for c in checks]
            table(rows, {"name": "Service", "result": "Result", "detail": "What happened",
                         "milliseconds": "Milliseconds", "checked_at": "Checked (UTC)"}, "system_checks_table")
            for row in rows:
                if row["state"] != "working":
                    st.text(f"{row['name']}: {row['detail']}")
            download_csv(rows, "system-check")
    with st.container(border=True):
        section("Backup", "Supabase's free plan makes no backups, so download one regularly and before every change.")
        st.caption("Holds machines, inspections, incidents, tickets, agent runs, rules and the audit log, with the "
                   "steps to restore them. It does not hold photos, assistant conversations or passwords. Keep the "
                   "file private.")
        if st.button("Prepare backup", icon=":material/archive:", disabled=not provider.live):
            try:
                with st.spinner("Collecting the records..."):
                    st.session_state.backup = (f"visionops-backup-{datetime.now(timezone.utc):%Y%m%d-%H%M}.zip",
                                               provider.backup())
            except ApiError as error:
                st.error(str(error))
        if ready := st.session_state.get("backup"):
            st.download_button("Download backup (ZIP)", ready[1], ready[0], "application/zip", type="primary",
                               icon=":material/download:")

with people_tab:  # last, because the page stops here for people who are not admins
    st.caption("Only an admin can see and change users. New accounts are made in Supabase, under Authentication, and "
               "start as operators.")
    users = load(provider.users, "users", "Loading users")
    if not users:
        empty_state("No users", "Accounts appear here after they are made in Supabase.", ":material/group:")
        st.stop()
    table([{**u, "role_name": label(u["role"]), "access": "On" if u["is_active"] else "Off"} for u in users],
          {"name": "Name", "role_name": "Role", "access": "Access", "created_at": "Added (UTC)"}, "users")
    by_id = {u["id"]: u for u in users}
    with st.container(border=True):
        section("Change a user", "A change works from the person's next click. You cannot change your own role or access.")
        chosen = by_id[st.selectbox("User", list(by_id), format_func=lambda i: by_id[i]["name"])]
        with st.form(f"user_{chosen['id']}", border=False):
            name = st.text_input("Name", chosen["name"], max_chars=120, key=f"name_{chosen['id']}").strip()
            role = st.selectbox("Role", ROLES, ROLES.index(chosen["role"]), format_func=label, key=f"role_{chosen['id']}")
            active = st.toggle("May use the app", chosen["is_active"], key=f"access_{chosen['id']}")
            if st.form_submit_button("Save user", type="primary"):
                if name:
                    act(lambda: provider.update_user(chosen["id"], {"name": name, "role": role, "is_active": active}),
                        "User saved.")
                else:
                    st.error("Give the user a name.")

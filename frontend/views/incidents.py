"""Incident Management: the maintenance workflow from a new incident to its resolution."""
import streamlit as st

from visionops.components import (
    act,
    download_csv,
    empty_state,
    load,
    page_header,
    section,
    severity_badge,
    status_badge,
    table,
)
from visionops.config import CATEGORIES, INCIDENT_STATUSES, SEVERITIES, WORK_STEPS, label
from visionops.data import get_provider

provider = get_provider()
page_header("Incident Management", "Maintenance work from a new incident to its resolution. Every step is saved.")
incidents = load(provider.incidents, "incidents", "Loading incidents")
technicians = load(provider.technicians, "technicians", "Loading technicians")
PRODUCTS = [c for group in CATEGORIES.values() for c in group]


@st.dialog("New incident")
def new_incident() -> None:
    assets = load(provider.assets, "incident_assets", "Loading machines")
    title = st.text_input("Title", max_chars=200)
    asset = st.selectbox("Machine", assets, format_func=lambda a: a["name"])
    severity = st.selectbox("Severity", SEVERITIES, index=1, format_func=label, key="new_severity")
    description = st.text_area("Description", max_chars=4000)
    if st.button("Create incident", type="primary"):
        if not title.strip() or asset is None:
            st.error("Add a title and choose a machine.")
        else:
            act(lambda: provider.create_incident({
                "title": title.strip(), "asset_id": asset["id"], "severity": severity,
                "description": description.strip(),
            }), "Incident created.")


def closing_form(incident: dict, status: str, button: str, question: str) -> None:
    """Resolving and rejecting both need a written note, which stays with the incident."""
    with st.form(f"{status}_{incident['id']}", border=False):
        note = st.text_area(question, max_chars=1000, key=f"note_{status}_{incident['id']}").strip()
        if st.form_submit_button(button):
            if note:
                act(lambda: provider.update_incident(incident["id"], {"status": status, "note": note}), "Saved.")
            else:
                st.error("Write a note first.")


def before_approval(incident: dict) -> None:
    number = incident["id"]
    st.markdown("**Next: propose the work.** A supervisor decides before a ticket is created.")
    if st.button("Investigate with the agent", icon=":material/smart_toy:", type="primary", disabled=not provider.live):
        act(lambda: provider.start_agent_run(number), "Started. Follow it in the Agent Control Center.")
    with st.expander("Write the ticket yourself", icon=":material/edit_note:"), st.form(f"propose_{number}", border=False):
        work = st.text_area("Work to be done", max_chars=4000, key=f"work_{number}").strip()
        st.caption("The priority comes from the priority rules.")
        if st.form_submit_button("Send for approval"):
            if len(work) < 10:
                st.error("Describe the work in at least 10 characters.")
            else:
                act(lambda: provider.propose_ticket(number, work), "Sent. A supervisor decides in the Agent Control Center.")
    with st.expander("Change the severity", icon=":material/swap_vert:"), st.form(f"edit_{number}", border=False):
        severity = st.selectbox("Severity", SEVERITIES, SEVERITIES.index(incident["severity"]), format_func=label,
                                key=f"severity_{number}")
        if st.form_submit_button("Save severity"):
            act(lambda: provider.update_incident(number, {"severity": severity}), "Severity saved.")
    with st.expander("Reject this incident", icon=":material/close:"):
        closing_form(incident, "rejected", "Reject", "Why is no work needed?")


def choose_technician(incident: dict) -> None:
    number, current = incident["id"], incident.get("technician_id")
    free = [t for t in technicians if t["is_active"] and t["id"] != current and t["open_jobs"] < t["max_open"]]
    if not free:
        st.caption("No other technician is free. Change the directory in the Technicians tab.")
        return
    with st.form(f"assign_{number}", border=False):
        chosen = st.selectbox("Technician", free, key=f"technician_{number}", format_func=lambda t: (
            f"{t['name']} ({t['open_jobs']} of {t['max_open']} jobs)"))
        if st.form_submit_button("Reassign" if current else "Assign"):
            act(lambda: provider.update_incident(number, {"technician_id": chosen["id"]}), f"Assigned to {chosen['name']}.")


def next_step(incident: dict) -> None:
    """Only the steps that are possible now. The database refuses all others."""
    number, status = incident["id"], incident["status"]
    if status in ("new", "under_investigation"):
        before_approval(incident)
    elif status == "awaiting_approval":
        st.info("A ticket is proposed. A supervisor approves or rejects it in the **Agent Control Center**, under "
                "**Approvals**.", icon=":material/hourglass_top:")
    elif status == "approved":
        st.warning("Approved, but nobody was free with the right skill. Choose a technician.", icon=":material/person_off:")
        choose_technician(incident)
    elif status == "assigned":
        if st.button("Start work", type="primary", icon=":material/play_arrow:"):
            act(lambda: provider.update_incident(number, {"status": "in_progress"}), "Work started.")
        choose_technician(incident)
    elif status == "in_progress":
        closing_form(incident, "resolved", "Mark as resolved", "What was done?")
        choose_technician(incident)
    elif status == "rejected" and st.button("Reopen", icon=":material/restart_alt:"):
        act(lambda: provider.update_incident(number, {"status": "new"}), "Reopened.")


def show_incident(incident: dict) -> None:
    left, right = st.columns([1.3, 1])
    with left.container(border=True):
        section(incident["title"])
        with st.container(horizontal=True):
            severity_badge(incident["severity"])
            status_badge(incident["status"])
        if incident["status"] in WORK_STEPS:
            place = WORK_STEPS.index(incident["status"])
            st.progress(place / (len(WORK_STEPS) - 1), text=f"Step {place + 1} of {len(WORK_STEPS)}")
        st.text(incident.get("description") or "No description.")
        st.caption(f"Machine: {incident.get('asset_name', '-')}. Inspection: {incident.get('inspection_id') or 'none'}. "
                   f"Technician: {incident.get('assignee') or 'nobody yet'}.")
        if incident.get("resolution"):
            st.markdown("**What was done**" if incident["status"] == "resolved" else "**Why it was rejected**")
            st.text(incident["resolution"])
        next_step(incident)
    for ticket in incident.get("tickets") or []:
        with right.container(border=True):
            section(f"Maintenance ticket {ticket['id']}")
            with st.container(horizontal=True):
                severity_badge(ticket["priority"])
                status_badge(incident["status"])
            st.text(ticket["title"])
            st.text(ticket["description"])
            st.caption(f"Approved in {ticket['approval_id']}. A ticket always has the status of its incident.")
    with right.container(border=True):
        section("History")
        for event in reversed(incident.get("events", [])):
            st.text(event["event"])
            st.caption(f"{event['created_at'][:16].replace('T', ' ')} UTC, {event['actor']}")


def show_incidents() -> None:
    with st.container(horizontal=True, vertical_alignment="bottom"):
        statuses = st.multiselect("Status", INCIDENT_STATUSES, format_func=label, placeholder="Any status",
                                  width=260, key="filter_status")
        severities = st.multiselect("Severity", SEVERITIES, format_func=label, placeholder="Any severity",
                                    width=260, key="filter_severity")
        if st.button("New incident", type="primary", icon=":material/add:"):
            new_incident()
    if not incidents:
        empty_state("No incidents yet", "Confirm a flagged inspection in Anomaly Analysis, or create one here.",
                    ":material/build:")
        return
    shown = [r for r in incidents if (not statuses or r["status"] in statuses)
             and (not severities or r["severity"] in severities)]
    if not shown:
        empty_state("Nothing matches", "Clear a filter to see more incidents.", ":material/filter_alt_off:")
        return
    table(shown, {"id": "Incident", "title": "Title", "severity": "Severity", "status": "Status",
                  "asset_name": "Machine", "assignee": "Technician", "created_at": "Created (UTC)"}, "incidents")
    download_csv([{k: v for k, v in r.items() if k not in ("events", "tickets")} for r in shown], "incidents")
    titles = {r["id"]: r["title"] for r in shown}
    incident_id = st.selectbox("Incident to open", list(titles), format_func=lambda i: f"{i}: {titles.get(i, '')}")
    show_incident(load(lambda: provider.incident(incident_id), "incident"))


def show_technicians() -> None:
    st.info("**Simulated directory.** These are not real people, and nobody is contacted. Approved work goes to an "
            "active technician with the right skill and the fewest open jobs.", icon=":material/science:")
    if technicians:
        table([{**t, "active": "Yes" if t["is_active"] else "No", "jobs": f"{t['open_jobs']} of {t['max_open']}",
                "can": ", ".join(label(s) for s in t["skills"]) or "Any product"} for t in technicians],
              {"name": "Name", "can": "Products", "jobs": "Open jobs", "active": "Active"}, "technicians")
    else:
        empty_state("No technicians yet", "Add one below.", ":material/engineering:")
    left, right = st.columns(2)
    with left, st.form("new_technician", clear_on_submit=True):
        section("Add a technician", "Only an admin can change the directory")
        name = st.text_input("Name", max_chars=120, key="technician_name").strip()
        skills = st.multiselect("Products", PRODUCTS, format_func=label, placeholder="Any product")
        most = st.number_input("Most open jobs", 1, 20, 3)
        if st.form_submit_button("Add technician", type="primary"):
            if name:
                act(lambda: provider.create_technician({"name": name, "skills": skills, "max_open": most}),
                    "Technician added.")
            else:
                st.error("Give the technician a name.")
    if technicians:
        with right.container(border=True):
            section("Change a technician")
            by_id = {t["id"]: t for t in technicians}
            chosen = by_id[st.selectbox("Technician", list(by_id), format_func=lambda i: by_id[i]["name"],
                                        key="technician_to_change")]
            with st.form(f"change_{chosen['id']}", border=False):
                skills = st.multiselect("Products", PRODUCTS, [s for s in chosen["skills"] if s in PRODUCTS],
                                        format_func=label, placeholder="Any product", key=f"skills_{chosen['id']}")
                most = st.number_input("Most open jobs", 1, 20, chosen["max_open"], key=f"most_{chosen['id']}")
                active = st.toggle("Active", chosen["is_active"], key=f"active_{chosen['id']}")
                if st.form_submit_button("Save technician"):
                    act(lambda: provider.update_technician(chosen["id"], {
                        "skills": skills, "max_open": most, "is_active": active}), "Technician saved.")


def show_rules() -> None:
    st.caption("When several rules match, the highest priority wins. The severity of the incident is the least a ticket "
               "can get. False alarms are not counted.")
    rules = load(provider.priority_rules, "priority_rules", "Loading the rules")
    if rules:
        table([{**r, "severity": r["priority"]} for r in rules],
              {"name": "Rule", "min_score": "Score of at least", "min_flagged": "Flagged in 24 hours, at least",
               "severity": "Priority"}, "priority_rules")
    else:
        empty_state("No rules", "Tickets get the severity of their incident.")


work_tab, people_tab, rules_tab = st.tabs(["Incidents", "Technicians", "Priority rules"])
with work_tab:
    show_incidents()
with people_tab:
    show_technicians()
with rules_tab:
    show_rules()

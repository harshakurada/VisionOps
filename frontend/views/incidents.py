"""Incident Management: maintenance tickets from report to resolution."""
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
from visionops.config import INCIDENT_STATUSES, SEVERITIES, label
from visionops.data import get_provider

provider = get_provider()
page_header("Incident Management", "Track maintenance work from report to resolution.")
incidents = load(provider.incidents, "incidents", "Loading incidents")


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


with st.container(horizontal=True, vertical_alignment="bottom"):
    statuses = st.multiselect("Status", INCIDENT_STATUSES, format_func=label, placeholder="Any status",
                              width=260, key="filter_status")
    severities = st.multiselect("Severity", SEVERITIES, format_func=label, placeholder="Any severity",
                                width=260, key="filter_severity")
    if st.button("New incident", type="primary", icon=":material/add:"):
        new_incident()

if not incidents:
    empty_state("No incidents yet", "Create one, or let a video inspection create it.", ":material/build:")
    st.stop()
shown = [
    r for r in incidents
    if (not statuses or r["status"] in statuses) and (not severities or r["severity"] in severities)
]
if not shown:
    empty_state("Nothing matches", "Clear a filter to see more incidents.", ":material/filter_alt_off:")
    st.stop()

table(shown, {"id": "Incident", "title": "Title", "severity": "Severity", "status": "Status",
              "asset_name": "Machine", "created_at": "Created (UTC)"}, "incidents")
download_csv([{k: v for k, v in r.items() if k != "events"} for r in shown], "incidents")

titles = {r["id"]: r["title"] for r in shown}
incident_id = st.selectbox("Incident to open", list(titles), format_func=lambda i: f"{i}: {titles.get(i, '')}")
incident = load(lambda: provider.incident(incident_id), "incident")

left, right = st.columns([1.3, 1])
with left.container(border=True):
    section("Details")
    with st.container(horizontal=True):
        severity_badge(incident["severity"])
        status_badge(incident["status"])
    st.text(incident.get("description") or "No description.")
    st.caption(f"Machine: {incident.get('asset_name', '-')}. Inspection: {incident.get('inspection_id') or 'none'}.")
    if incident["status"] != "resolved" and not incident.get("tickets") and st.button(
            "Investigate with the agent", icon=":material/smart_toy:", disabled=not provider.live):
        act(lambda: provider.start_agent_run(incident_id), "Started. Follow it in the Agent Control Center.")
    with st.form(f"edit_{incident_id}", border=False):
        status = st.selectbox("Status", INCIDENT_STATUSES, INCIDENT_STATUSES.index(incident["status"]),
                              format_func=label, key=f"status_{incident_id}")
        severity = st.selectbox("Severity", SEVERITIES, SEVERITIES.index(incident["severity"]),
                                format_func=label, key=f"severity_{incident_id}")
        assignee = st.text_input("Assignee", incident.get("assignee") or "", max_chars=120,
                                 key=f"assignee_{incident_id}")
        if st.form_submit_button("Save changes", type="primary"):
            act(lambda: provider.update_incident(incident_id, {
                "status": status, "severity": severity, "assignee": assignee.strip() or None,
            }), "Incident updated.")
for ticket in incident.get("tickets") or []:
    with right.container(border=True):
        section(f"Maintenance ticket {ticket['id']}")
        severity_badge(ticket["priority"])
        st.text(ticket["title"])
        st.text(ticket["description"])
        st.caption(f"Approved in {ticket['approval_id']}. Track the work with the incident's status.")
with right.container(border=True):
    section("History")
    for event in reversed(incident.get("events", [])):
        st.text(event["event"])
        st.caption(f"{event['created_at'][:16].replace('T', ' ')} UTC, {event['actor']}")

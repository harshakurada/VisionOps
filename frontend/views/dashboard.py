"""Executive Dashboard."""
import streamlit as st

from visionops import charts
from visionops.components import empty_state, load, page_header, section, table
from visionops.data import get_provider

provider = get_provider()
page_header("Executive Dashboard", "Machine health, open work and recent activity.")
data = load(provider.dashboard, "dashboard", "Loading the dashboard")

tiles = {
    "Machines monitored": "machines",
    "Active incidents": "active_incidents",
    "Anomalies detected": "anomalies",
    "Pending maintenance": "pending_maintenance",
    "Resolved incidents": "resolved_incidents",
}
with st.container(key="kpis"):
    for title, field in tiles.items():
        st.metric(title, data.get(field, 0), border=True)
st.caption("Anomalies cover the last 14 days. Pending maintenance is approved work that has not started.")

left, right = st.columns([1.7, 1])
with left.container(border=True):
    section("Inspections per day", "Last 14 days")
    if data.get("daily"):
        charts.daily_inspections(data["daily"], "daily")
    else:
        empty_state("No inspections yet", "Run one from Visual Inspection to start this chart.")
with right.container(border=True):
    section("Active incidents by severity", "Excludes resolved and rejected incidents")
    if data.get("severity"):
        charts.severity_distribution(data["severity"], "severity")
    else:
        empty_state("No active incidents", "Incidents that need work will be counted here.")

left, right = st.columns([1.7, 1])
with left.container(border=True):
    section("Recent activity")
    if data.get("activity"):
        table(data["activity"], {"created_at": "Time (UTC)", "action": "Event", "target_id": "Record",
                                 "actor": "By"}, "activity")
    else:
        empty_state("No activity yet", "Inspections, approvals and changes will appear here.")
    st.page_link("views/audit.py", label="Open Audit Logs", icon=":material/arrow_forward:")
with right.container(border=True):
    section("Model performance", "Mean image AUROC from imported experiments")
    results = [r for r in load(provider.experiments, "experiments") if r.get("image_auroc") is not None]
    if results:
        charts.experiment_metric(results, "image_auroc", "model_performance")
    else:
        empty_state("Not measured yet", "Real results appear after the Module 2 experiments. "
                    "No sample scores are shown.", ":material/pending:")
    st.page_link("views/research.py", label="Open Analytics and Research", icon=":material/arrow_forward:")

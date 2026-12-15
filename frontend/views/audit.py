"""Audit Logs: who did what, and when."""
import streamlit as st

from visionops.components import download_csv, empty_state, load, page_header, table
from visionops.data import get_provider

provider = get_provider()
page_header("Audit Logs", "Who did what, and when. Entries cannot be edited here.")
logs = load(provider.audit_logs, "audit", "Loading the audit log")
if not logs:
    empty_state("No entries yet", "Inspections, approvals and changes are recorded here.", ":material/history:")
    st.stop()

with st.container(horizontal=True, vertical_alignment="bottom"):
    actor = st.selectbox("Person or system", ["Everyone", *sorted({r["actor"] for r in logs})], width=260)
    search = st.text_input("Search events and records", icon=":material/search:", width=320)
needle = search.lower()
shown = [
    r for r in logs
    if actor in ("Everyone", r["actor"]) and needle in f"{r['action']} {r['target_id']}".lower()
]
if shown:
    table(shown, {"created_at": "Time (UTC)", "actor": "By", "action": "Event", "target_id": "Record"}, "audit")
    download_csv(shown, "audit-log")
else:
    empty_state("Nothing matches", "Change the filters to see more entries.", ":material/filter_alt_off:")

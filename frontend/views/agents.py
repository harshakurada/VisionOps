"""Agent Control Center: agent runs and the approvals they wait for."""
import streamlit as st

from visionops.components import (
    act,
    empty_state,
    load,
    needs_backend,
    page_header,
    section,
    severity_badge,
    status_badge,
    table,
)
from visionops.config import label
from visionops.data import get_provider

provider = get_provider()
page_header("Agent Control Center", "Follow agent runs and decide on the changes they propose.")
approvals = load(provider.approvals, "approvals", "Loading approvals")
runs = load(provider.agent_runs, "runs", "Loading agent runs")
pending = [a for a in approvals if a["status"] == "pending"]


def approval_card(approval: dict) -> None:
    payload, key = approval.get("payload", {}), approval["id"]
    with st.container(border=True):
        section(payload.get("title") or label(approval["action"]))
        with st.container(horizontal=True, vertical_alignment="center"):
            if payload.get("severity"):
                severity_badge(payload["severity"])
            st.caption(f"{label(approval['action'])} for {payload.get('asset_name', 'unknown machine')}, "
                       f"from {payload.get('inspection_id') or 'no inspection'}")
        st.text(payload.get("description", ""))
        reason = st.text_input("Reason (required to reject)", key=f"reason_{key}", max_chars=500).strip()
        with st.container(horizontal=True):
            approve = st.button("Approve", type="primary", key=f"approve_{key}", icon=":material/check:")
            reject = st.button("Reject", key=f"reject_{key}", icon=":material/close:")
        if approve:
            act(lambda: provider.decide(key, "approved", reason), "Approved. The change was made.")
        if reject and not reason:
            st.error("Add a reason before rejecting.")
        elif reject:
            act(lambda: provider.decide(key, "rejected", reason), "Rejected. Nothing was changed.")


approvals_tab, runs_tab, start_tab = st.tabs(["Approvals", "Runs", "Start a run"])

with approvals_tab:
    st.caption(f"{len(pending)} waiting. The agent cannot change anything until a person approves it here.")
    if not pending:
        empty_state("Nothing to approve", "Proposed changes will wait here for your decision.",
                    ":material/task_alt:")
    for item in pending:
        approval_card(item)

with runs_tab:
    if not runs:
        empty_state("No agent runs yet", "Runs you or an automation start will be listed here.")
    else:
        table(runs, {"id": "Run", "goal": "Goal", "status": "Status", "created_at": "Started (UTC)"}, "runs")
        run_id = st.selectbox("Run to review", [r["id"] for r in runs], width=260)
        run = load(lambda: provider.agent_run(run_id), "run")
        with st.container(border=True):
            section("Steps")
            for step in run.get("steps", []):
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.markdown(f"{step['step_no']}. `{step['tool']}`", width="content")
                    status_badge(step["status"])

with start_tab:
    goal = st.text_area("Goal", max_chars=1000, placeholder="For example: Review today's flagged inspections",
                        disabled=not provider.live)
    if st.button("Start run", type="primary", disabled=not provider.live, icon=":material/play_arrow:"):
        if goal.strip():
            act(lambda: provider.start_agent_run(goal.strip()), "Agent run started.")
        else:
            st.error("Describe the goal first.")
    needs_backend("The agent")

"""Agent Control Center: investigations, the approvals they wait for, and notifications."""
import streamlit as st

from visionops.components import (
    act,
    empty_state,
    load,
    needs_backend,
    page_header,
    plain,
    section,
    severity_badge,
    show_source,
    status_badge,
    table,
)
from visionops.config import label
from visionops.data import ApiError, get_provider

TOOLS = {
    "get_inspection_result": "Read the inspection", "get_machine_history": "Read the machine's history",
    "search_maintenance_manual": "Search the manuals", "retrieve_safety_procedure": "Look up safety steps",
    "generate_incident_report": "Write the report", "request_supervisor_approval": "Ask for approval",
    "send_notification": "Tell the team", "create_maintenance_ticket": "Create the ticket",
}
CHOSEN_BY = {"rule": "Fixed step", "model": "Chosen by the model", "person": "Done by a person"}
STEP_ICONS = {"completed": ":material/check_circle:", "failed": ":material/error:", "blocked": ":material/block:"}
OUTCOMES = {
    "ticket_proposed": "A maintenance ticket is proposed and waits for a decision under **Approvals**.",
    "ticket_created": "A person approved the proposal, and the maintenance ticket was created. Follow the work in Incident "
                      "Management.",
    "ticket_rejected": "A person rejected the proposal. No ticket was created.",
    "person_needed": "The agent did not propose a ticket. Look at the incident in Incident Management, then write the "
                     "ticket yourself or reject the incident.",
}
EVIDENCE = {"enough": ("Evidence found for every part", "green"), "partial": ("Some evidence is missing", "orange"),
            "none": ("Not enough evidence for a recommendation", "red")}

provider = get_provider()
page_header("Agent Control Center", "The agent investigates an incident on its own, then stops and asks a person "
                                    "before anything is changed.")
approvals = load(provider.approvals, "approvals", "Loading approvals")
runs = load(provider.agent_runs, "runs", "Loading investigations")
pending = [a for a in approvals if a["status"] == "pending"]


def approval_card(approval: dict) -> None:
    payload, key = approval.get("payload", {}), approval["id"]
    with st.container(border=True):
        section(payload.get("title") or label(approval["action"]))
        with st.container(horizontal=True, vertical_alignment="center"):
            if payload.get("severity"):
                severity_badge(payload["severity"])
            st.caption(f"{label(approval['action'])} for {payload.get('asset_name', 'unknown machine')}. "
                       f"Incident: {payload.get('incident_id') or 'none'}. Run: {approval.get('run_id') or 'none'}.")
        if payload.get("priority_reason"):
            st.caption(f"Priority: {plain(payload['priority_reason'])}")
        st.text(payload.get("description", ""))
        for source in payload.get("sources") or []:
            show_source(source)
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


def show_statements(title: str, statements: list[dict], nothing: str) -> None:
    st.markdown(f"**{title}**")
    for i, statement in enumerate(statements, 1):
        marks = "".join(f":gray-badge[{n}]" for n in statement["sources"])
        st.markdown(f"{i}. {plain(statement['text'])} {marks}")
    if not statements:
        st.caption(nothing)


def show_report(report: dict) -> None:
    with st.container(border=True):
        section("Incident report")
        text, color = EVIDENCE[report["evidence"]]
        st.badge(text, color=color)
        show_statements("What the records say", report["findings"], "Nothing could be supported by a record.")
        show_statements("Recommended by the manuals", report["recommendations"],
                        "The manuals do not support any recommendation for this incident.")
        show_statements("Safety", report["safety"], "No safety procedure was found. Follow your site's own rules.")
        unknown = [*report["gaps"], *([report["missing"]] if report["missing"] else [])]
        if unknown:
            st.info("Not known:\n" + "\n".join(f"- {plain(gap)}" for gap in unknown), icon=":material/search_off:")
        if report["removed"]:
            st.caption(f"{report['removed']} statement(s) were removed, because their sources did not support them.")
        for source in report["sources"]:
            show_source(source)


def show_step(step: dict) -> None:
    chosen, output = CHOSEN_BY.get(step.get("chosen_by"), ""), step.get("output") or {}
    with st.expander(f"{step['step_no']}. {TOOLS.get(step['tool'], step['tool'])} · {chosen} · {label(step['status'])}",
                     icon=STEP_ICONS.get(step["status"], ":material/pending:")):
        if step.get("why"):
            unchecked = " (the model's own words, not checked)" if step["chosen_by"] == "model" else ""
            st.markdown(f"**Why{unchecked}:** {plain(step['why'])}")
        st.caption(f"Tool `{step['tool']}`" + (f", {step['latency_ms'] / 1000:.1f} s" if step.get("latency_ms") else ""))
        if output.get("error"):
            st.error(plain(output["error"]))
        if output.get("note"):
            st.info(plain(output["note"]))
        st.markdown("**Input**")
        st.json(step.get("input") or {})
        st.markdown("**Output**")
        st.json(output, expanded=False)


def follow(run_id: str) -> None:
    """Show one run. While it is working, refresh it every few seconds."""
    first = load(lambda: provider.agent_run(run_id), "run")
    started_as = first["status"]

    @st.fragment(run_every=4 if started_as == "running" else None)
    def show() -> None:
        try:
            run = provider.agent_run(run_id) if started_as == "running" else first
        except ApiError as error:
            st.error(str(error))
            return
        if run["status"] != started_as:  # the lists on the page have changed too
            st.rerun()
        with st.container(horizontal=True, vertical_alignment="center"):
            status_badge(run["status"])
            if run["status"] == "running":
                st.caption("Working. This takes a minute or two, because the free language model has to pause between "
                           "questions.")
        if run.get("outcome"):
            st.markdown(OUTCOMES[run["outcome"]])
        if run.get("error"):
            st.error(plain(run["error"]))
        for approval in run.get("approvals") or []:
            if approval.get("reason"):
                st.caption(f"Reason given for {approval['id']}: {plain(approval['reason'])}")
        if run["status"] in ("running", "waiting_approval") and st.button(
                "Cancel this run", key=f"cancel_{run_id}", icon=":material/stop_circle:", disabled=not provider.live):
            act(lambda: provider.cancel_agent_run(run_id), "Cancelled. Nothing was changed.")
        if run.get("report"):
            show_report(run["report"])
        section("Every step", "What the agent did, who chose it, and what came back. Each call also has an entry in the audit log.")
        for step in run.get("steps", []):
            show_step(step)
        if run.get("model"):
            st.caption(f"Report written by {plain(run['model'])}. {run.get('tokens_used') or 0:,} tokens used.")

    show()


approvals_tab, runs_tab, start_tab, notes_tab = st.tabs(
    ["Approvals", "Investigations", "Start one", "Notifications"])

with approvals_tab:
    st.caption(f"{len(pending)} waiting. The agent cannot change anything until a person approves it here. Check the "
               "sources before you approve.")
    if not pending:
        empty_state("Nothing to approve", "Proposed tickets will wait here for your decision.", ":material/task_alt:")
    for item in pending:
        approval_card(item)

with runs_tab:
    if not runs:
        empty_state("No investigations yet", "Start one from an incident.")
    else:
        table(runs, {"id": "Run", "goal": "Goal", "status": "Status", "created_at": "Started (UTC)"}, "runs")
        goals = {r["id"]: r["goal"] for r in runs}
        chosen_run = st.selectbox("Investigation to open", list(goals), format_func=lambda i: f"{i}: {goals.get(i, '')}")
        follow(chosen_run)

with start_tab:
    incidents = [i for i in load(provider.incidents, "agent_incidents", "Loading incidents") if i["status"] in ("new", "under_investigation")]
    if not incidents:
        empty_state("Nothing to investigate", "The agent works on new incidents. Create one in Incident Management first.")
    else:
        incident = st.selectbox("Incident", incidents, format_func=lambda i: f"{i['id']}: {i['title']}")
        st.caption("The agent reads the inspection, the machine's history and the manuals, writes a report, and may "
                   "propose a maintenance ticket. You do not have to click through the steps. The records and passages "
                   "it reads are sent to Groq, which runs the language model.")
        if st.button("Start investigation", type="primary", disabled=not provider.live, icon=":material/play_arrow:"):
            act(lambda: provider.start_agent_run(incident["id"]), "Started. Follow it under Investigations.")
    needs_backend("The agent")

with notes_tab:
    notifications = load(provider.notifications, "notifications", "Loading notifications")
    st.caption("Messages from the workflow and the agent. They are shown here only; nothing is sent by email or phone.")
    if not notifications:
        empty_state("No notifications", "New incidents, approvals and assigned work are announced here.",
                    ":material/notifications:")
    for note in notifications:
        with st.container(border=True):
            st.markdown(f":material/notifications: **{plain(note['title'])}**")
            st.text(note["message"])
            st.caption(f"{note['created_at'][:16].replace('T', ' ')} UTC, for {note.get('recipient') or 'Supervisors'}, "
                       f"{note.get('incident_id') or 'no incident'}")

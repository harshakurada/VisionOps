"""Automation Center: rules that start agent runs."""
import streamlit as st

from visionops.components import act, empty_state, load, page_header, section, table
from visionops.data import get_provider

provider = get_provider()
page_header("Automation Center", "Rules that start the agent when an inspection leads to a new incident.")
rules = load(provider.automations, "automations", "Loading rules")


def rule_card(rule: dict) -> None:
    enabled = rule["is_enabled"]
    with st.container(border=True):
        text, control = st.columns([4, 1], vertical_alignment="center")
        with text:
            st.text(rule["name"])
            st.badge("On" if enabled else "Off", color="green" if enabled else "gray")
            st.caption(f"When: a new incident comes from an inspection with a score of {rule['min_score']:.2f} or more. "
                       "Then: start the agent.")
        if control.button("Turn off" if enabled else "Turn on", key=f"switch_{rule['id']}"):
            act(lambda: provider.set_automation(rule["id"], not enabled),
                f"Rule turned {'off' if enabled else 'on'}.")


left, right = st.columns([1.7, 1])
with left:
    section("Rules")
    if not provider.live:
        st.caption(":material/link_off: You can edit rules here, but none run until the backend is connected.")
    if not rules:
        empty_state("No rules yet", "Create one to start the agent automatically.", ":material/bolt:")
    for item in rules:
        rule_card(item)
    if rules:
        section("Rule history")
        names = {r["id"]: r["name"] for r in rules}
        rule_id = st.selectbox("Rule", list(names), format_func=names.get)
        history = load(lambda: provider.automation_runs(rule_id), "rule_history")
        if history:
            table(history, {"created_at": "Time (UTC)", "inspection_id": "Inspection", "status": "Status",
                            "agent_run_id": "Investigation", "error": "Why it was skipped"},
                  "rule_history")
        else:
            empty_state("Not run yet", "Each time this rule starts a review, it is listed here.")

with right, st.form("new_rule"):
    section("New rule")
    name = st.text_input("Name", max_chars=120)
    min_score = st.slider("Minimum anomaly score", 0.0, 1.0, 0.5, 0.05)
    st.caption("An incident comes from an inspection when a person confirms the defect, or when a video meets the conditions "
               "set for it. A ticket still needs approval.")
    if st.form_submit_button("Create rule", type="primary"):
        if name.strip():
            act(lambda: provider.create_automation({
                "name": name.strip(), "trigger": "anomaly_detected", "min_score": min_score,
                "action": "start_agent_run", "is_enabled": False,
            }), "Rule created. Turn it on when you are ready.")
        else:
            st.error("Give the rule a name.")

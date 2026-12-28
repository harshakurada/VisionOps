"""Analytics and Research: charts counted from saved records, model results, explanations and limits."""
import io
import zipfile
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

from visionops import analytics as an
from visionops import charts
from visionops.components import act, download_csv, empty_state, load, page_header, section, table
from visionops.config import SEVERITIES, label
from visionops.data import get_provider

METRICS = {
    "image_auroc": "Image AUROC", "image_ap": "Image average precision", "image_precision": "Image precision",
    "image_recall": "Image recall", "image_f1": "Image F1", "pixel_auroc": "Pixel AUROC",
    "pixel_aupro": "Pixel AUPRO", "pixel_ap": "Pixel average precision", "pixel_f1": "Pixel F1",
    "latency_ms": "Milliseconds per image",
}
LIMITS = [
    "A model exists only for the 27 dataset product categories. For any other product the result means nothing.",
    "Photos must look like the dataset's: same product, angle, distance, background and light. A new scene can be "
    "flagged because it is new, not because the part is damaged.",
    "The models find what is unusual. They do not name the defect or its cause, so the defect categories on this page "
    "are product categories, plus the publisher's label when a dataset image was inspected.",
    "Heatmaps are blurry: one patch covers 8 x 8 pixels, so outlines are usually larger than the defect.",
    "Test-set precision is higher than a real line would give, because the test sets hold far more defects.",
    "Some thresholds come from few normal images (12 for toothbrush). One random seed was used.",
    "Confirmed and false-alarm counts come from the people who reviewed flags. They cover only reviewed flags and "
    "are not a test-set measurement.",
]
PLAN = [
    ("Anomaly detection", "PaDiM and PatchCore on MVTec AD and VisA", "AUROC, AUPRO, AP, F1, latency", "Done (Module 3)"),
    ("Ablation", "Backbone, layers, memory size, resolution on MVTec AD", "Change against PatchCore", "Module 10"),
    ("Retrieval and answers", "Keyword, vector and combined search", "Recall@5, MRR, citations", "Done (Module 5)"),
    ("Agent", "Task scenarios with the real model", "Completion, tool use, unapproved actions", "Planned"),
]

provider = get_provider()
page_header("Analytics and Research", "Trends, maintenance, the agent and the models, counted from saved records.")


def basis(count: int, what: str) -> None:
    """Say where the numbers come from, under every chart."""
    if provider.live:
        st.caption(f":material/verified: **Measured.** Counted from {count} saved {what}.")
    else:
        st.caption(f":material/science: **Illustrative.** {count} made-up sample {what}, not results.")


def share(value: float | None, part: int, whole: int) -> tuple[str, str]:
    return ("-", "Not enough records yet") if value is None else (f"{value:.0%}", f"{part} of {whole}")


# Filters, in one row above everything ---------------------------------------------------------------------------

today = datetime.now(timezone.utc).date()
assets = load(provider.assets, "analytics_assets", "Loading machines")
names = {a["id"]: a["name"] for a in assets}
dates_col, machines_col, source_col, severity_col = st.columns([1.2, 1.6, 1, 1])
picked = dates_col.date_input("Dates (UTC)", (today - timedelta(days=29), today), max_value=today,
                              help="At most 366 days.")
chosen = machines_col.multiselect("Machines", list(names), format_func=names.get, placeholder="All machines")
sources = source_col.multiselect("Inspection source", ["image", "webcam", "video"], format_func=label,
                                 placeholder="All sources")
severities = severity_col.multiselect("Incident severity", SEVERITIES, format_func=label,
                                      placeholder="All severities")
if not isinstance(picked, tuple) or len(picked) != 2:
    st.info("Choose the last day of the range too.", icon=":material/date_range:")
    st.stop()
start, end = picked
if (end - start).days >= 366:
    st.error("Choose a range of at most 366 days.")
    st.stop()

data = load(lambda: provider.analytics(start, end, chosen), "analytics", "Counting records")
experiments = load(provider.experiments, "experiments", "Loading experiments")
inspections = [r for r in data["inspections"] if not sources or r["source"] in sources]
incidents = [r for r in data["incidents"] if not severities or r["severity"] in severities]
runs, automation, approvals = data["agent_runs"], data["automation_runs"], data["approvals"]
if data.get("truncated"):
    st.warning(f"Only the newest {data['limit']} records of {', '.join(data['truncated'])} are counted. "
               "Choose a shorter range.", icon=":material/warning:")

if data.get("own_inspections_only"):
    st.info("Inspection numbers cover only your own inspections. Engineers and admins see everyone's.",
            icon=":material/person:")

reviews = an.review_counts(inspections)
agent, auto = an.agent_summary(runs), an.automation_summary(automation)
decisions = an.approval_summary(approvals)
states = {s: sum(an.incident_state(r["status"]) == s for r in incidents) for s in ("resolved", "pending", "rejected")}

for column, (title, (value, note)) in zip([*st.columns(3), *st.columns(3)], [
        ("Flagged inspections", (reviews["flagged"], f"Out of {reviews['inspections']} finished inspections.")),
        ("Incidents reported", (len(incidents), "Reported in this date range.")),
        ("Resolved incidents", (states["resolved"], f"{states['pending']} still pending.")),
        ("Agent completion", share(agent["completion"], agent["done"], agent["ended"])),
        ("Automation success", share(auto["success"], auto["counts"]["succeeded"], auto["judged"])),
        ("Approval rate", share(decisions["approval_rate"], decisions["counts"]["approved"], decisions["decided"])),
]):
    column.metric(title, value, border=True, help=note)
if provider.live:
    st.caption(f":material/verified: **Measured** from saved records, {start:%d %b %Y} to {end:%d %b %Y}. "
               "Rates show '-' until there are records to count.")
else:
    st.caption(":material/science: **Illustrative.** Made-up sample records, so these numbers are not results.")

tabs = st.tabs(["Inspections", "Maintenance", "Agent and automation", "Models", "Explainability", "Report"])

# 1-3: inspections ---------------------------------------------------------------------------------------------

with tabs[0]:
    with st.container(border=True):
        section("Anomalies detected over time", "Finished inspections per day, by the model's decision")
        if reviews["inspections"]:
            charts.daily_inspections(an.anomalies_over_time(inspections, start, end), "an_daily")
        else:
            empty_state("No inspections in this range", "Change the dates or machines, or run an inspection.")
        basis(reviews["inspections"], "inspections")
    left, right = st.columns(2)
    with left.container(border=True):
        section("Defect category distribution", "Flagged inspections by the product the machine makes")
        categories = an.flagged_by_category(inspections)
        if categories:
            charts.bars([c.replace("_", " ").capitalize() for c in categories], list(categories.values()),
                        "an_categories")
        else:
            empty_state("Nothing flagged", "Flagged inspections will be counted here.")
        basis(reviews["flagged"], "flagged inspections")
    with right.container(border=True):
        section("Severity distribution", "Every incident reported in this range, whatever its status")
        if incidents:
            charts.severity_distribution(an.severity_counts(incidents), "an_severity")
        else:
            empty_state("No incidents in this range", "Reported incidents will be counted here.")
        basis(len(incidents), "incidents")
    with st.container(border=True):
        section("Did people agree with the flags?", "Reviews from Anomaly Analysis")
        cols = st.columns(4)
        cols[0].metric("Confirmed", reviews["confirmed"])
        cols[1].metric("False alarms", reviews["false_alarms"])
        cols[2].metric("Not reviewed", reviews["unreviewed"])
        cols[3].metric("Confirmed share", *share(reviews["confirmed_share"], reviews["confirmed"],
                                                  reviews["confirmed"] + reviews["false_alarms"])[:1])
    known = an.known_defect_types(inspections)
    if known:
        with st.container(border=True):
            section("Known defect types", "Only dataset images carry the publisher's defect label")
            table(known, {"category": "Product", "defect_type": "Defect type (publisher's label)",
                          "images": "Images inspected", "flagged": "Flagged by the model"}, "an_known")
    download_csv(inspections, "analytics-inspections")

# 4-6: maintenance ---------------------------------------------------------------------------------------------

with tabs[1]:
    machines = an.by_machine(incidents)
    with st.container(border=True):
        section("Machine-wise incident history", "Incidents reported per machine, by where they stand now")
        if machines:
            charts.machine_incidents(machines, "an_machines")
            table(machines, {"machine": "Machine", "incidents": "Incidents", "pending": "Pending",
                             "resolved": "Resolved", "rejected": "Rejected", "critical_or_high": "High or critical",
                             "last_reported_at": "Last reported (UTC)"}, "an_machine_table")
        else:
            empty_state("No incidents in this range", "Change the dates or machines.")
        basis(len(incidents), "incidents")
    left, right = st.columns(2)
    with left.container(border=True):
        section("Maintenance response times", "Median hours from the report to each stage")
        times = an.response_times(incidents)
        reached = [t for t in times if t["median_hours"] is not None]
        if reached:
            charts.bars([f"{t['stage']} ({t['incidents']})" for t in reached], [t["median_hours"] for t in reached],
                        "an_response", digits=1)
            st.caption("The number in brackets is how many incidents reached that stage. Rejected incidents are left out.")
        else:
            empty_state("No stage reached yet", "Times appear once an incident gets an approved ticket.")
        basis(len(incidents), "incidents")
    with right.container(border=True):
        section("Resolved versus pending", "Incidents reported per day, by where they stand now")
        if incidents:
            charts.stacked_days(an.state_over_time(incidents, start, end),
                                [("resolved", "Resolved"), ("pending", "Pending"), ("rejected", "Rejected")],
                                "an_states")
        else:
            empty_state("No incidents in this range", "Change the dates or machines.")
        basis(len(incidents), "incidents")
    if incidents:
        timings = an.incident_timings(incidents)
        with st.expander("Each incident's timings", icon=":material/timer:"):
            table(timings, {"id": "Incident", "machine": "Machine", "severity": "Severity", "status": "Status",
                            "created_at": "Reported", "hours_to_ticket": "Hours to ticket",
                            "hours_to_assigned": "Hours to assigned", "hours_to_started": "Hours to start",
                            "hours_to_closed": "Hours to resolved"}, "an_timings")
        download_csv(timings, "analytics-incident-timings")

# 8-10: agent, automation, approvals ----------------------------------------------------------------------------

with tabs[2]:
    left, right = st.columns(2)
    with left.container(border=True):
        section("Agent task completion rate", "Investigations that finished their job, of those that ended")
        st.metric("Completion", *share(agent["completion"], agent["done"], agent["ended"])[:1],
                  help="Completed, or finished with a proposal that waits for a person. Running ones are not counted.")
        if agent["runs"]:
            counts = agent["counts"]
            charts.bars([label(s) for s in counts], list(counts.values()), "an_agent")
        else:
            empty_state("No investigations in this range", "Start one from an incident or let a rule start it.")
        basis(agent["runs"], "investigations")
    with right.container(border=True):
        section("Automation success rate", "Rule firings that started an investigation which then finished")
        st.metric("Success", *share(auto["success"], auto["counts"]["succeeded"], auto["judged"])[:1],
                  help="Firings skipped because another rule already started the agent are not counted.")
        if auto["runs"]:
            counts = auto["counts"]
            shown = [k for k in counts if counts[k]]
            charts.bars([label(k) for k in shown], [counts[k] for k in shown], "an_automation")
            if auto["reasons"]:
                table(auto["reasons"], {"reason": "Why a rule could not start the agent", "times": "Times"},
                      "an_reasons")
        else:
            empty_state("No rule firings in this range", "Turn on a rule in the Automation Center.")
        basis(auto["runs"], "rule firings")
    with st.container(border=True):
        section("Human approval statistics", "Every ticket the agent or a person proposed needs a supervisor")
        cols = st.columns(4)
        cols[0].metric("Approved", decisions["counts"]["approved"])
        cols[1].metric("Rejected", decisions["counts"]["rejected"])
        cols[2].metric("Waiting", decisions["counts"]["pending"])
        cols[3].metric("Median decision time", "-" if decisions["median_decision_hours"] is None
                       else an.hours_text(decisions["median_decision_hours"]))
        if decisions["requests"]:
            charts.bars(["Approved", "Rejected", "Waiting"], list(decisions["counts"].values()), "an_approvals",
                        colors=[charts.tokens()["series"][0], charts.tokens()["series"][1], charts.tokens()["neutral"]])
        basis(decisions["requests"], "approval requests")
    download_csv(runs, "analytics-agent-runs")

# 7: models, with comparison -------------------------------------------------------------------------------------

with tabs[3]:
    st.caption("Test-set scores are measured on the publishers' test images, never sampled. "
               "Field results come from this system's own inspections.")
    with st.container(border=True):
        section("Model comparison", "PaDiM against PatchCore, per product category, on the test sets")
        if experiments:
            left, right = st.columns(2)
            dataset = left.selectbox("Dataset", sorted({r["dataset"] for r in experiments}),
                                     format_func=lambda d: {"mvtec_ad": "MVTec AD", "visa": "VisA"}.get(d, d))
            rows = [r for r in experiments if r["dataset"] == dataset]
            measured = [m for m in METRICS if any(r.get(m) is not None for r in rows)]
            metric = right.selectbox("Metric", measured, format_func=METRICS.get)
            compared = an.method_comparison(experiments, dataset, metric)
            digits = 0 if metric == "latency_ms" else 3
            charts.method_comparison(compared, "an_compare", digits)
            means = compared.mean().rename("mean").to_frame().T
            st.dataframe(means.style.format(f"{{:.{digits}f}}"), hide_index=True)
            st.caption("Precision, recall and F1 use a threshold set on held-out normal images, never on test images.")
            table(rows, {"method": "Method", "category": "Category", "seed": "Seed",
                         **{m: METRICS[m] for m in measured}, "commit_sha": "Commit"}, "experiments")
            download_csv(rows, "experiments")
        else:
            empty_state("Not measured yet", "Scores appear after real experiments are imported. "
                        "No sample scores are shown.", ":material/pending:")
        if provider.live and st.button(
                "Load latest results", icon=":material/database:",
                help="Copies the newest measured results from the fitting run and switches inspections to its models. "
                     "Admins only."):
            act(provider.load_results, "Results loaded. Inspections now use these models.")
    with st.container(border=True):
        section("Model performance in the field", "This system's inspections in the chosen range, per method")
        field = an.live_models(inspections)
        if field and any(f["method"] != "Unknown" for f in field):
            table([{**f, "confirmed_share": None if f["confirmed_share"] is None else round(f["confirmed_share"], 3)}
                   for f in field],
                  {"method": "Method", "inspections": "Inspections", "flagged": "Flagged", "confirmed": "Confirmed",
                   "false_alarms": "False alarms", "confirmed_share": "Confirmed share of reviewed flags",
                   "median_latency_ms": "Median milliseconds"}, "an_field")
            st.caption("Confirmed share counts reviewed flags only. It says nothing about defects the model missed.")
        else:
            empty_state("No model inspections in this range", "Field numbers appear after real inspections.")
        basis(reviews["inspections"], "inspections")
    section("Experiment plan", "What is measured, and in which module.")
    table([dict(zip(("area", "experiment", "measures", "module"), row)) for row in PLAN],
          {"area": "Area", "experiment": "Experiment", "measures": "Measures", "module": "Status"}, "plan")

# Explainability and limitations -----------------------------------------------------------------------------------

with tabs[4]:
    with st.container(border=True):
        section("How close each decision was", "Every score divided by its model's threshold. Above 1 is flagged")
        ratios = an.score_ratios(inspections)
        if ratios:
            charts.score_ratios(ratios, "an_ratios")
            close = sum(0.8 <= r["ratio"] <= 1.25 for r in ratios)
            st.caption(f"{close} of {len(ratios)} decisions were close calls (within 20% of the threshold). "
                       "Those are the ones worth a person's second look.")
        else:
            empty_state("No scored inspections in this range", "Scores appear after real inspections.")
        basis(len(ratios), "scored inspections")
    left, right = st.columns(2)
    with left.container(border=True):
        section("How a flag is explained")
        st.markdown(
            "- **Score and threshold.** The score is the distance from the nearest normal patch in the model's memory. "
            "The threshold was set on held-out normal images only.\n"
            "- **Heatmap.** Each 8 x 8 patch is coloured by its own distance, so the hot area is where the picture "
            "differs most from normal. Open any inspection in Anomaly Analysis to see it.\n"
            "- **Regions.** The hot areas are saved as boxes in the anomalies table, with their size and score.\n"
            "- **Agent reports.** Every finding cites the inspection, the machine history or a manual page it came "
            "from, and nothing becomes a ticket without a supervisor's approval.")
        st.page_link("views/anomaly_analysis.py", label="Open Anomaly Analysis", icon=":material/arrow_forward:")
    with right.container(border=True):
        section("Limitations")
        st.markdown("\n".join(f"- {item}" for item in LIMITS))
        st.caption("From docs/vision-model.md and docs/model-report.md.")

# Downloadable report --------------------------------------------------------------------------------------------

with tabs[5]:
    picked_names = [names.get(a, a) for a in chosen]
    notes = []
    if sources:
        notes.append(f"Only inspections from: {', '.join(label(s) for s in sources)}.")
    if severities:
        notes.append(f"Only incidents of severity: {', '.join(label(s) for s in severities)}.")
    if data.get("own_inspections_only"):
        notes.append("Inspection numbers cover only the inspections of the person who made this report.")
    text = an.report({**data, "inspections": inspections, "incidents": incidents}, provider.live, picked_names,
                     experiments, notes)
    prefix = "" if provider.live else "SAMPLE-"
    stamp = f"{start:%Y%m%d}-{end:%Y%m%d}"
    st.caption("The report uses the filters above. Sample reports say so at the top and in the file name.")
    with st.container(border=True):
        st.markdown(text)
    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("report.md", text)
        for name, rows in [("inspections", inspections), ("incidents", an.incident_timings(incidents)),
                           ("machines", an.by_machine(incidents)), ("agent_runs", runs),
                           ("automation_runs", automation), ("approvals", approvals), ("experiments", experiments)]:
            archive.writestr(f"{name}.csv", pd.DataFrame(rows).to_csv(index=False))
    left, right = st.columns(2)
    left.download_button("Download report (Markdown)", text, f"{prefix}visionops-report-{stamp}.md", "text/markdown",
                         icon=":material/description:")
    right.download_button("Download report and data (ZIP)", bundle.getvalue(),
                          f"{prefix}visionops-analytics-{stamp}.zip", "application/zip",
                          icon=":material/folder_zip:")

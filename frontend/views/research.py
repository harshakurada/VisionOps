"""Analytics and Research: measured results and what still has to be run."""
import streamlit as st

from visionops import charts
from visionops.components import act, download_csv, empty_state, load, page_header, section, table
from visionops.data import get_provider

METRICS = {
    "image_auroc": "Image AUROC", "image_ap": "Image average precision", "image_precision": "Image precision",
    "image_recall": "Image recall", "image_f1": "Image F1", "pixel_auroc": "Pixel AUROC",
    "pixel_aupro": "Pixel AUPRO", "pixel_ap": "Pixel average precision", "pixel_f1": "Pixel F1",
    "latency_ms": "Milliseconds per image",
}
ACCURACY = "Image and pixel AUROC, AUPRO, AP, F1, latency"
PLAN = [
    ("Anomaly detection", "PaDiM baseline on MVTec AD", ACCURACY, "Module 3"),
    ("Anomaly detection", "PatchCore on MVTec AD", ACCURACY, "Module 3"),
    ("Anomaly detection", "PaDiM and PatchCore on VisA", ACCURACY, "Module 3"),
    ("Ablation", "Backbone, layers, memory size, resolution on MVTec AD", "Change against PatchCore", "Module 10"),
    ("Retrieval and answers", "Keyword, vector and combined search", "Recall@5, MRR, citations", "Module 5"),
    ("Agent", "About 40 task scenarios", "Completion, tool use, unapproved actions", "Module 7"),
]

provider = get_provider()
st.title("Analytics and Research", anchor=False)
st.caption("Measured results only. This page never shows sample scores.")
experiments = load(provider.experiments, "experiments", "Loading experiments")

section("Results")
if experiments:
    dataset = st.selectbox("Dataset", sorted({r["dataset"] for r in experiments}), width=260)
    rows = [r for r in experiments if r["dataset"] == dataset]
    measured = [m for m in METRICS if any(r.get(m) is not None for r in rows)]
    if measured:
        metric = st.selectbox("Metric", measured, format_func=METRICS.get, width=260)
        with st.container(border=True):
            section(METRICS[metric], "Mean over the imported categories and seeds for each method")
            charts.experiment_metric([r for r in rows if r.get(metric) is not None], metric, "metric",
                                     digits=0 if metric == "latency_ms" else 3)
    st.caption("Precision, recall and F1 use a threshold set on held-out normal images, never on test images.")
    table(rows, {"method": "Method", "category": "Category", "seed": "Seed",
                 **{m: METRICS[m] for m in measured}, "commit_sha": "Commit"}, "experiments")
    download_csv(rows, "experiments")
else:
    empty_state("No results yet", "Scores appear here after real experiments are run and imported.",
                ":material/pending:")
if provider.live and st.button(
        "Load latest results", icon=":material/database:",
        help="Copies the newest measured results from the fitting run and switches inspections to its models. "
             "Admins only."):
    act(provider.load_results, "Results loaded. Inspections now use these models.")

section("Experiment plan", "What will be measured, and in which module.")
table([dict(zip(("area", "experiment", "measures", "module"), row)) for row in PLAN],
      {"area": "Area", "experiment": "Experiment", "measures": "Measures", "module": "Planned in"}, "plan")

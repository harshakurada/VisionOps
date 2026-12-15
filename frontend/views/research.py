"""Analytics and Research: measured results and what still has to be run."""
import streamlit as st

from visionops import charts
from visionops.components import download_csv, empty_state, load, page_header, section, table
from visionops.data import get_provider

METRICS = {
    "image_auroc": "Image AUROC", "image_ap": "Image average precision", "image_f1": "Image F1",
    "pixel_auroc": "Pixel AUROC", "pixel_aupro": "Pixel AUPRO", "pixel_ap": "Pixel average precision",
}
ACCURACY = "Image and pixel AUROC, AUPRO, AP, F1"
PLAN = [
    ("Anomaly detection", "PaDiM baseline on MVTec AD", ACCURACY, "Module 2"),
    ("Anomaly detection", "PatchCore on MVTec AD", ACCURACY, "Module 2"),
    ("Anomaly detection", "PatchCore on VisA", ACCURACY, "Module 10"),
    ("Anomaly detection", "EfficientAD speed comparison", "Accuracy and latency", "Module 10"),
    ("Ablation", "Backbone, layers, memory size, resolution", "Change against PatchCore", "Module 10"),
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
            charts.experiment_metric([r for r in rows if r.get(metric) is not None], metric, "metric")
    table(rows, {"method": "Method", "category": "Category", "seed": "Seed",
                 **{m: METRICS[m] for m in measured}, "commit_sha": "Commit"}, "experiments")
    download_csv(rows, "experiments")
else:
    empty_state("No results yet", "Scores appear here after real experiments are run and imported.",
                ":material/pending:")

section("Experiment plan", "What will be measured, and in which module.")
table([dict(zip(("area", "experiment", "measures", "module"), row)) for row in PLAN],
      {"area": "Area", "experiment": "Experiment", "measures": "Measures", "module": "Planned in"}, "plan")

section("Datasets")
table([
    {"name": "MVTec AD", "content": "15 object and texture categories",
     "license": "CC BY-NC-SA 4.0 (non-commercial)"},
    {"name": "VisA", "content": "12 objects, 10,821 images", "license": "CC BY 4.0"},
], {"name": "Dataset", "content": "Contents", "license": "License"}, "datasets")

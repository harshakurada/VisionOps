"""Datasets: the public images the models learn from and are tested on."""
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import streamlit as st

from visionops import charts
from visionops.components import act, download_csv, empty_state, load, section, table
from visionops.config import DATASETS, label
from visionops.data import get_provider

SPLITS = {"train": "Train", "validation": "Validation", "test": "Test"}
LABELS = {"normal": "Normal", "anomaly": "Defective"}
PAGE = 25

provider = get_provider()


@st.cache_data(ttl=3600, max_entries=200, show_spinner="Loading pictures...")
def pictures(wanted: tuple[tuple[int, str, int], ...], _provider) -> list[bytes]:
    """Fetch (image ID, view, size) pictures together. The same public pictures suit every user."""
    with ThreadPoolExecutor(6) as pool:
        return list(pool.map(lambda item: _provider.dataset_picture(*item), wanted))


def show(wanted: list[tuple[int, str, int]], captions: list[str], key: str, columns: int) -> None:
    found = load(lambda: pictures(tuple(wanted), provider), key, "Loading pictures")
    for column, content, caption in zip(st.columns(columns), found, captions):
        column.image(content, caption=caption, width="stretch")


def samples(dataset: dict, category: str) -> None:
    """Normal and defective test images side by side."""
    marked = st.toggle("Mark the defects", value=True, help="Shows the dataset's own ground truth in red.")
    for kind, title in (("normal", "Normal"), ("anomaly", "Defective")):
        section(title)
        # Spread across the category so different defects appear
        query = dict(category=category, split="test", label=kind)
        total = stats[(stats.category == category) & (stats.split == "test") & (stats.label == kind)].images.sum()
        rows = []
        for i in range(min(4, int(total))):
            page = load(lambda: provider.dataset_images(
                dataset["id"], limit=1, offset=int(i * total / 4), **query), f"sample_{kind}_{i}", "Loading samples")
            rows += page["items"]
        view = "overlay" if marked and kind == "anomaly" else "original"
        show([(r["id"], view, 384) for r in rows],
             [label(r["defect_type"]) if r["defect_type"] else r["filename"] for r in rows], f"pictures_{kind}", 4)


def browse(dataset: dict, category: str) -> None:
    """Pick one image and see its details and ground truth."""
    with st.container(horizontal=True, vertical_alignment="bottom"):
        split = st.selectbox("Split", [None, *SPLITS], format_func=lambda s: SPLITS.get(s, "All splits"), width=160)
        kind = st.selectbox("Label", [None, *LABELS], format_func=lambda k: LABELS.get(k, "All labels"), width=160)
        defects = sorted(stats[stats.category == category].defect_type.dropna().unique())
        defect = st.selectbox("Defect", [None, *defects], width=280,
                              format_func=lambda d: label(d) if d else "All defects")
        mine = stats[stats.category == category]
        for field, value in (("split", split), ("label", kind), ("defect_type", defect)):
            mine = mine[mine[field] == value] if value else mine
        total = int(mine.images.sum())
        pages = max(1, -(-total // PAGE))
        page = st.number_input("Page", 1, pages, width=130, key=f"page_{category}_{split}_{kind}_{defect}")
    if not total:
        empty_state("Nothing matches", "Change a filter to see images.", ":material/filter_alt_off:")
        return
    rows = load(lambda: provider.dataset_images(
        dataset["id"], limit=PAGE, offset=(page - 1) * PAGE, category=category, split=split, label=kind,
        defect_type=defect), "dataset_images", "Loading images")["items"]
    st.caption(f"{total:,} images. Page {page} of {pages}. Click the box beside a row to choose an image.")
    frame = pd.DataFrame(rows)
    frame["split"], frame["label"] = frame["split"].map(SPLITS), frame["label"].map(LABELS)
    frame["defect_type"] = [label(d) for d in frame["defect_type"]]
    picked = st.dataframe(
        frame, hide_index=True, height=280, on_select="rerun", selection_mode="single-row",
        key=f"pick_{category}_{split}_{kind}_{defect}_{page}",
        column_order=["filename", "split", "label", "defect_type", "width", "height"],
        column_config={"filename": "File", "split": "Split", "label": "Label", "defect_type": "Defect",
                       "width": "Width", "height": "Height"},
    ).selection.rows
    details(dataset, rows[picked[0] if picked else 0])


def details(dataset: dict, row: dict) -> None:
    section(row["filename"])
    if row["label"] == "anomaly":
        views = {"original": "Original", "overlay": "Defect marked in red", "mask": "Ground-truth mask"}
        show([(row["id"], view, 640) for view in views], list(views.values()), "detail", 3)
    else:
        show([(row["id"], "original", 640)], ["Original. Normal images have no defect to mark."], "detail", 3)
    area = row.get("mask_share")
    facts = {
        "Dataset": dataset["name"], "Category": row["category"], "Path in the dataset": row["path"],
        "Split": SPLITS[row["split"]] + (" (held out from official training images)"
                                         if row["split"] == "validation" else ""),
        "Label": LABELS[row["label"]], "Defect": label(row["defect_type"]),
        "Defect area": f"{area * 100:.3f}% of the image" if area is not None else "-",
        "Size": f"{row['width']} x {row['height']} pixels, {row['bytes'] / 1e6:.2f} MB",
        "Problems found": ", ".join(row["problems"]) or "None",
        "Fingerprint (SHA-256)": row["sha256"],
    }
    st.dataframe(pd.DataFrame(facts.items(), columns=["Detail", "Value"]), hide_index=True, key="facts")


def statistics(dataset: dict) -> None:
    counts = stats.assign(group=stats.split.map(SPLITS) + " " + stats.label.map(LABELS).str.lower())
    wide = counts.pivot_table(index="category", columns="group", values="images", aggfunc="sum", fill_value=0)
    order = ["Train normal", "Validation normal", "Test normal", "Test defective"]
    wide = wide.reindex(columns=order, fill_value=0).reset_index()
    with st.container(border=True):
        section("Images in each category")
        charts.images_by_category(pd.DataFrame({
            "category": wide["category"], "normal": wide[order[:3]].sum(axis=1), "anomaly": wide[order[3]]}),
            "by_category")
    table(wide.to_dict("records"), {"category": "Category", **{name: name for name in order}}, "split_counts")
    download_csv(wide.to_dict("records"), f"{dataset['id']}-statistics")


def about(dataset: dict) -> None:
    summary = dataset["summary"]
    st.markdown(f"**Licence:** [{dataset['license']}]({dataset['license_url']})  \n"
                f"**Source:** [{dataset['source_url']}]({dataset['source_url']})  \n"
                f"**Cite as:** {dataset['citation']}")
    section("Quality checks", "Every image and mask was opened and measured when the dataset was prepared.")
    copies = summary["duplicates"]
    checks = [
        *({"check": label(name), "found": f"{count} images"} for name, count in summary["problems"].items()),
        {"check": "Exact duplicate images", "found": f"{copies['extra']} extra copies"},
        {"check": "Same image in official training and test", "found": f"{copies['train_and_test']} groups"},
        {"check": "Same image with conflicting labels", "found": f"{copies['label_conflicts']} groups"},
    ]
    table(checks, {"check": "Check", "found": "Found"}, "checks")
    st.caption("Train and test follow the publisher's split. Validation is ours: 20% of each category's "
               "training images, all normal, used to choose thresholds.")


def load_records(missing: list[dict]) -> None:
    for item in missing:
        if st.button(f"Load {item['name']} records", icon=":material/database:", key=f"load_{item['id']}"):
            act(lambda: provider.load_dataset(item["id"]), f"{item['name']} loaded.")


st.title("Datasets", anchor=False)
st.caption("Public images used to fit and test the anomaly models. Labels and masks come from the publishers.")
loaded = load(provider.datasets, "datasets", "Loading datasets")
missing = [d for d in DATASETS if d["id"] not in {row["id"] for row in loaded}]

if missing:
    if provider.live:
        empty_state("Some datasets are not loaded yet", "An admin loads the image records once. It takes a few "
                    "seconds.", ":material/database:")
        load_records(missing)
    else:
        empty_state("Images need the backend", "This page only shows real dataset images, so there is no sample "
                    "data here.", ":material/link_off:")
    table(missing, {"name": "Dataset", "content": "Contents", "license": "Licence", "link": "Source"}, "published")
if not loaded:
    st.stop()

by_name = {d["name"]: d for d in loaded}
chosen = by_name[st.segmented_control("Dataset", list(by_name), default=next(iter(by_name)), required=True)]
stats = pd.DataFrame(load(lambda: provider.dataset_stats(chosen["id"]), "dataset_stats", "Loading statistics"))

numbers = chosen["summary"]
with st.container(key="kpis"):
    st.metric("Images", f"{numbers['images']:,}", border=True)
    st.metric("Categories", numbers["categories"], border=True)
    st.metric("Defective", f"{int(stats[stats.label == 'anomaly'].images.sum()):,}", border=True)
    st.metric("Ground-truth masks", f"{numbers['masks']:,}", border=True)

TABS = ["Samples", "Browse images", "Statistics", "About and checks"]
tab = st.segmented_control("View", TABS, default=TABS[0], required=True, label_visibility="collapsed")
if tab in TABS[:2]:
    category = st.selectbox("Category", sorted(stats.category.unique()), width=260,
                            key=f"category_{chosen['id']}", format_func=label)
    (samples if tab == TABS[0] else browse)(chosen, category)
else:
    (statistics if tab == TABS[2] else about)(chosen)

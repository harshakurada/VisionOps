"""Measures how often the manual search finds the right page. Writes docs/search-report.md.

    python evaluate_search.py text OUT       save each manual's text by page, for writing questions
    python evaluate_search.py run REPORT     measure and write the report

The manuals are public documents of the US government. They are downloaded for the test and not kept.
"""
import json
import math
import re
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

import httpx
import numpy as np

from visionops_api.assistant import FLOOR, PASSAGES
from visionops_api.document_worker import to_embed
from visionops_data.store import Release
from visionops_knowledge.embedder import Embedder
from visionops_knowledge.reader import passages, read_pages

HERE = Path(__file__).parent
MANUALS = {
    "motors": ("Improving Motor and Drive System Performance (US Department of Energy)",
               "https://www.energy.gov/sites/default/files/2014/04/f15/amo_motors_sourcebook_web.pdf"),
    "pumps": ("Improving Pumping System Performance (US Department of Energy)",
              "https://www.energy.gov/sites/prod/files/2014/05/f16/pump.pdf"),
    "lockout": ("29 CFR 1910.147, The control of hazardous energy (lockout/tagout)",
                "https://www.govinfo.gov/content/pkg/CFR-2023-title29-vol5/pdf/CFR-2023-title29-vol5-sec1910-147.pdf"),
}


def load() -> dict[str, list[str]]:
    pages = {}
    for name, (_, url) in MANUALS.items():
        response = httpx.get(url, follow_redirects=True, timeout=120)
        response.raise_for_status()
        pages[name] = read_pages(response.content)
        print(f"{name}: {len(pages[name])} pages", flush=True)
    return pages


def save_text(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, pages in load().items():
        (out / f"{name}.txt").write_text(
            "\n".join(f"===== {name} page {i}\n{page}" for i, page in enumerate(pages, 1)), encoding="utf-8")


def flat(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def keyword_ranking(texts: list[str], question: str) -> np.ndarray:
    """BM25, the usual search by words, to compare with."""
    documents = [flat(t).split() for t in texts]
    average = sum(map(len, documents)) / len(documents)
    scores = np.zeros(len(texts))
    counts = [Counter(d) for d in documents]
    for word in set(flat(question).split()):
        holding = sum(word in c for c in counts)
        weight = math.log(1 + (len(texts) - holding + 0.5) / (holding + 0.5))
        scores += [weight * c[word] * 2.5 / (c[word] + 1.5 * (0.25 + 0.75 * len(d) / average))
                   for c, d in zip(counts, documents)]
    return np.argsort(-scores, kind="stable")


def measure(order: np.ndarray, right: set[int]) -> dict:
    """right holds every passage on a page that answers the question."""
    place = next(i for i, passage in enumerate(order, 1) if passage in right)
    return {"1": place == 1, "3": place <= 3, "5": place <= 5, "mrr": 1 / place}


def run(report: Path) -> None:
    questions = json.loads((HERE / "search_questions.json").read_text(encoding="utf-8"))
    pages = load()
    rows = [{"manual": name, **p} for name in pages for p in passages(pages[name])]
    texts = [to_embed(MANUALS[r["manual"]][0], r["content"]) for r in rows]
    embedder = Embedder(Release(HERE / "models.json", Path("embedder-files")))
    embedder.question("warm up")
    started = time.perf_counter()
    vectors = embedder.passages(texts)
    embedding = (time.perf_counter() - started) / len(texts) * 1000

    results, misses, best, waits = {"meaning": [], "keywords": []}, [], [], []
    for item in questions["answerable"]:
        answer_pages = {i for i, page in enumerate(pages[item["manual"]], 1) if flat(item["phrase"]) in flat(page)}
        right = {i for i, r in enumerate(rows) if r["manual"] == item["manual"] and r["page"] in answer_pages}
        if not right:
            raise SystemExit(f"The phrase of this question is not in the manual: {item}")
        started = time.perf_counter()
        scores = vectors @ embedder.question(item["question"])
        waits.append((time.perf_counter() - started) * 1000)
        order = np.argsort(-scores, kind="stable")
        results["meaning"].append(measure(order, right))
        results["keywords"].append(measure(keyword_ranking(texts, item["question"]), right))
        best.append(scores.max())
        if not results["meaning"][-1]["5"]:
            found = rows[order[0]]
            misses.append(f"- \"{item['question']}\" Expected {item['manual']} page "
                          f"{' or '.join(map(str, sorted(answer_pages)))}, first result was {found['manual']} page {found['page']}.")
    other = [float((vectors @ embedder.question(q)).max()) for q in questions["unanswerable"]]

    def line(name: str, key: str) -> str:
        values = results[key]
        share = [f"{np.mean([v[k] for v in values]):.0%}" for k in ("1", "3", "5")]
        return f"| {name} | {' | '.join(share)} | {np.mean([v['mrr'] for v in values]):.2f} |"

    count = len(questions["answerable"])
    lines = [
        "# Manual search report", "",
        f"Generated by `backend/evaluate_search.py` on {date.today()}. Every number was measured.", "",
        f"{count} questions were asked about {len(MANUALS)} public manuals with {sum(map(len, pages.values()))} pages, "
        f"split into {len(rows)} passages. A question counts as found when a passage from a page with the answer is "
        f"among the first results. The assistant reads the first {PASSAGES}.", "",
        "| Search | Right page first | In the first 3 | In the first 5 | MRR |", "| --- | --- | --- | --- | --- |",
        line("By meaning (bge-small, used in the app)", "meaning"), line("By keywords (BM25, for comparison)", "keywords"),
        "", "MRR is the average of 1 divided by the place of the first right result. 1.00 would be perfect.", "",
        "## Questions the manuals do not answer", "",
        f"The best similarity was {min(best):.2f} to {max(best):.2f} for the answerable questions, and {min(other):.2f} to "
        f"{max(other):.2f} for {len(other)} questions the manuals do not answer. Passages below {FLOOR:.2f} are never "
        f"given to the language model. That alone stops {sum(o < FLOOR for o in other)} of the {len(other)}, and wrongly "
        f"stops {sum(b < FLOOR for b in best)} of the {count} answerable ones. For the rest, the language model has to "
        "say that the answer is missing.", "",
        "## Speed", "",
        f"On GitHub's machine: {embedding:.0f} ms to process one passage, {np.median(waits):.0f} ms for one question.", "",
        "## Questions missed in the first 5", "", *(misses or ["None."]), "",
        "## Limits", "",
        "- We wrote the questions ourselves after reading the manuals, so they may be easier than real ones.",
        "- The questions avoid the manuals' own words on purpose. That favours the search by meaning, so the gap to "
        "keyword search would be smaller with questions that use the exact terms.",
        f"- {count} questions are few: one question is {1 / count:.0%}.",
        "- This measures the search only. How good the written answers are has not been measured yet.", "",
        "## Manuals", "", *(f"- [{title}]({url})" for title, url in MANUALS.values()), "",
        "The questions are in [search_questions.json](../backend/search_questions.json).", ""]
    report.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    {"text": save_text, "run": run}[sys.argv[1]](Path(sys.argv[2]))

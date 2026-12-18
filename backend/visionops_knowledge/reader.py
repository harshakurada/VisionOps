"""Turns a PDF into passages. A passage never crosses a page, so its page number is always exact."""
import re
from collections import Counter
from threading import Lock

MAX_PAGES = 600
SIZE, OVERLAP = 1300, 220  # in characters. About 300 tokens, well inside the embedding model's limit of 512
PDFIUM = Lock()  # the PDF library is not safe to use from two threads at once

BULLET = re.compile(r"^\s*(?:[•●▪■○◦*–-]\s|\(?(?:\d{1,2}|[a-zA-Z]|[ivx]{1,4})[.)]\s)")
CONTENTS_LINE = re.compile(r"(?:\.\s?){4,}\s*[\divxlc-]+\s*$")  # "Lubrication ........ 14"
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\"“•])")


class BadDocument(Exception):
    """The file cannot be used. The message is safe to show."""


def read_pages(content: bytes) -> list[str]:
    """The text of every page. Scanned pages have none."""
    import pypdfium2 as pdfium

    if not content.startswith(b"%PDF-"):
        raise BadDocument("This file is not a PDF.")
    with PDFIUM:
        try:
            pdf = pdfium.PdfDocument(content)
        except pdfium.PdfiumError as error:
            if "password" in str(error).lower():
                raise BadDocument("This PDF is locked with a password. Add an unlocked copy.") from None
            raise BadDocument("This PDF could not be read. It may be damaged.") from None
        try:
            if len(pdf) > MAX_PAGES:
                raise BadDocument(f"This PDF has {len(pdf)} pages. The most allowed is {MAX_PAGES}.")
            pages = []
            for number in range(len(pdf)):
                try:
                    page = pdf[number]
                    text = page.get_textpage()
                    pages.append(tidy(text.get_text_bounded()))
                    text.close()
                    page.close()
                except pdfium.PdfiumError:
                    raise BadDocument(f"Page {number + 1} of this PDF could not be read. It may be damaged.") from None
        finally:
            pdf.close()
    if sum(map(len, pages)) < 100:
        raise BadDocument("No text was found in this PDF. It may be a scan, which cannot be read yet.")
    return pages


def tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\ufffe\u00ad\x02]\n?", "", text)  # a word split over two lines
    text = re.sub(r"[\x00-\x08\x0b-\x1f\ufffd]", "", text)  # Postgres refuses some of these
    return "\n".join(line for part in text.split("\n") if (line := re.sub(r"[ \t\u00a0]+", " ", part).strip()))


def without_furniture(pages: list[str]) -> list[str]:
    """Remove running headers, footers and lines of a table of contents. They match every search a little."""
    def shape(line: str) -> str:
        return re.sub(r"\d+", "#", line)

    split = [page.split("\n") for page in pages]
    edges = Counter(s for lines in split for s in {shape(line) for line in lines[:2] + lines[-2:]})
    often = max(3, 0.2 * len(pages))
    cleaned = []
    for lines in split:
        last = len(lines) - 2
        cleaned.append("\n".join(
            line for i, line in enumerate(lines)
            if not ((i < 2 or i >= last) and edges[shape(line)] >= often) and not CONTENTS_LINE.search(line)))
    return cleaned


def sentences(text: str) -> list[tuple[str, str]]:
    """Pieces of text, each with what joins it to the one before: a space, or a new line for headings and lists."""
    blocks, previous = [], ""
    for line in filter(None, text.split("\n")):
        heading = len(previous) < 60 and not re.search(r"[.,;:–-]$", previous) and line[0].isupper()
        if not blocks or BULLET.match(line) or re.search(r"[.!?:]$", previous) or heading:
            blocks.append(line)
        else:
            blocks[-1] += " " + line
        previous = line
    pieces = []
    for block in blocks:
        joint = "\n"
        for sentence in SENTENCE_END.split(block):
            while len(sentence) > SIZE:  # a long table has no sentence ends
                cut = sentence.rfind(" ", 0, SIZE)
                cut = cut if cut > 0 else SIZE
                pieces.append((joint, sentence[:cut]))
                sentence, joint = sentence[cut:].strip(), " "
            if sentence:
                pieces.append((joint, sentence))
            joint = " "
    return pieces


def page_passages(text: str) -> list[str]:
    passages, current = [], []

    def length(pieces) -> int:
        return sum(len(joint) + len(piece) for joint, piece in pieces)

    def keep() -> None:
        passage = "".join(joint + piece for joint, piece in current).strip()
        if sum(c.isalpha() for c in passage) >= 15:
            passages.append(passage)

    for piece in sentences(text):
        if current and length(current) + length([piece]) > SIZE:
            keep()
            # Repeat the last sentences, so that a thought cut in half is still found whole
            while current and (length(current) > OVERLAP or length(current) + length([piece]) > SIZE):
                current.pop(0)
        current.append(piece)
    if current:
        keep()
    return passages


def passages(pages: list[str]) -> list[dict]:
    """[{page, chunk_index, content}], with pages counted from 1 as a PDF viewer does."""
    found = [(number, text) for number, page in enumerate(without_furniture(pages), 1) for text in page_passages(page)]
    return [{"page": page, "chunk_index": i, "content": text} for i, (page, text) in enumerate(found)]

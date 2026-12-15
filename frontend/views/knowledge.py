"""Knowledge Center: the documents the assistant may use."""
import streamlit as st

from visionops.components import act, empty_state, load, needs_backend, page_header, section, table
from visionops.config import MAX_UPLOAD_MB
from visionops.data import get_provider

provider = get_provider()
page_header("Knowledge Center", "Manuals and procedures the assistant and agent can quote.")
documents = load(provider.documents, "documents", "Loading documents")

left, right = st.columns([1.7, 1])
with left:
    section("Documents")
    search = st.text_input("Search titles", placeholder="For example: motor", icon=":material/search:")
    shown = [d for d in documents if search.lower() in d["title"].lower()]
    if shown:
        table(shown, {"title": "Title", "pages": "Pages", "license": "License", "status": "Status",
                      "created_at": "Added (UTC)"}, "documents")
    elif documents:
        empty_state("Nothing matches", "Try a different word.", ":material/search_off:")
    else:
        empty_state("No documents yet", "Add a PDF manual to give the assistant something to quote.")

with right.container(border=True):
    section("Add a document")
    upload = st.file_uploader("PDF file", type=["pdf"], max_upload_size=MAX_UPLOAD_MB)
    title = st.text_input("Title", max_chars=200)
    license_name = st.text_input("License or permission", max_chars=200,
                                 help="Only add documents you are allowed to use.")
    is_pdf = bool(upload) and upload.getvalue()[:5] == b"%PDF-"
    if upload and not is_pdf:
        st.error("This file is not a valid PDF.")
    ready = bool(provider.live and is_pdf and title.strip() and license_name.strip())
    if st.button("Add document", type="primary", disabled=not ready):
        act(lambda: provider.upload_document(upload.name, upload.getvalue(), title.strip(), license_name.strip()),
            "Document added. It can be searched once processing finishes.")
    needs_backend("Document processing")

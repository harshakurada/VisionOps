"""Knowledge Center: the documents the assistant may use, and a search by meaning."""
import streamlit as st

from visionops.components import act, empty_state, load, needs_backend, page_header, section, table
from visionops.config import MAX_PDF_MB
from visionops.data import ApiError, get_provider

provider = get_provider()
page_header("Knowledge Center", "Manuals and procedures the assistant and agent can quote.")
documents = load(provider.documents, "documents", "Loading documents")
ready = [d for d in documents if d["status"] == "ready"]

left, right = st.columns([1.7, 1])
with left:
    section("Documents")
    filter_text = st.text_input("Filter by title", placeholder="For example: motor", icon=":material/filter_list:")
    shown = [d for d in documents if filter_text.lower() in d["title"].lower()]
    if shown:
        table(shown, {"title": "Title", "pages": "Pages", "passages": "Passages", "license": "License",
                      "status": "Status", "created_at": "Added (UTC)"}, "documents")
    elif documents:
        empty_state("Nothing matches", "Try a different word.", ":material/search_off:")
    else:
        empty_state("No documents yet", "Add a PDF manual to give the assistant something to quote.")
    for document in documents:
        if document["status"] == "failed" and document.get("error"):
            st.warning(f"{document['title']}: {document['error']}", icon=":material/error:")
    if provider.live and any(d["status"] == "processing" for d in documents):
        st.caption("A document is being made searchable. A long manual takes a few minutes.")
        st.button("Refresh", icon=":material/refresh:")

with right.container(border=True):
    section("Add a document")
    upload = st.file_uploader("PDF file", type=["pdf"], max_upload_size=MAX_PDF_MB)
    title = st.text_input("Title", max_chars=200, help="Name the machine, so that its manual is easy to find.")
    license_name = st.text_input("License or permission", max_chars=200,
                                 help="Only add documents you are allowed to use.")
    is_pdf = bool(upload) and upload.getvalue()[:5] == b"%PDF-"
    if upload and not is_pdf:
        st.error("This file is not a valid PDF.")
    complete = bool(provider.live and is_pdf and title.strip() and license_name.strip())
    if st.button("Add document", type="primary", disabled=not complete):
        act(lambda: provider.upload_document(upload.name, upload.getvalue(), title.strip(), license_name.strip()),
            "Document added. It can be searched once processing finishes.")
    st.caption("The text is kept, not the PDF itself. Scanned pages without text cannot be read. "
               "Adding needs the engineer or admin role.")
    needs_backend("Document processing")

section("Search the manuals", "Finds passages by meaning, so the words do not have to match. No language model is used.")
with st.form("search", border=False):
    words, place, go = st.columns([3, 1.4, 0.7], vertical_alignment="bottom")
    query = words.text_input("What are you looking for?", max_chars=1000,
                             placeholder="For example: how much grease does a bearing need")
    where = place.selectbox("Document", [None, *ready], format_func=lambda d: d["title"] if d else "All documents")
    searched = go.form_submit_button("Search", icon=":material/search:", disabled=not (provider.live and ready),
                                     width="stretch")
if searched and len(query.strip()) < 2:
    st.error("Type what you are looking for.")
elif searched:
    try:
        with st.spinner("Searching. The first search can take a minute while the model starts..."):
            found = provider.search(query.strip(), where and where["id"])
    except ApiError as error:
        st.error(str(error))
    else:
        for passage in found:
            with st.container(border=True):
                st.markdown(f":material/description: **Page {passage['page']}**")
                st.caption(f"{passage['title']} · similarity {passage['similarity']:.2f}")
                st.text(passage["content"])
        if found:
            st.caption("The closest passages are always shown, even when none of them answers the question.")

if provider.live and documents:
    with st.expander("Delete a document", icon=":material/delete:"):
        chosen = st.selectbox("Document to delete", documents, format_func=lambda d: f"{d['title']} ({d['id']})")
        sure = st.checkbox("Yes, delete it and its passages. Earlier answers keep what they quoted.")
        if st.button("Delete document", disabled=not sure):
            act(lambda: provider.delete_document(chosen["id"]), "Document deleted.")
        st.caption("This needs the admin role.")

"""Manuals, semantic search and the assistant. docs/knowledge.md explains the method."""
import hashlib
import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Form, Request, UploadFile

from visionops_knowledge.embedder import as_text

from . import assistant, machine_records
from .auth import Admin, AnyUser, Engineer
from .errors import Problem
from .routes import NEWEST, db
from .schemas import Question, RecordId, Search

log = logging.getLogger("visionops")
router = APIRouter()
MAX_PDF_BYTES = 30 * 1024 * 1024
Text = Annotated[str, Form(min_length=1, max_length=200, pattern=r"\S")]


@router.get("/documents")
def documents(request: Request, user: AnyUser):
    return {"items": db(request).select(
        "documents", select="id,title,license,pages,passages,status,error,created_at", **NEWEST)}


@router.post("/documents", status_code=202)
def add_document(request: Request, user: Engineer, file: UploadFile, title: Text, license: Text):
    """Reads the text straight away, so an unusable file is refused at once. Making it searchable takes longer."""
    from visionops_knowledge.reader import BadDocument, passages, read_pages

    worker = request.app.state.documents
    worker.check_space()
    content = file.file.read(MAX_PDF_BYTES + 1)
    if len(content) > MAX_PDF_BYTES:
        raise Problem(413, "too_large", "This PDF is larger than 30 MB. Choose a smaller one.")
    try:
        pages = read_pages(content)
    except BadDocument as error:
        raise Problem(422, "invalid", str(error)) from None
    found = passages(pages)
    if not found:
        raise Problem(422, "invalid", "No usable text was found in this PDF.")
    title = title.strip()
    new_id = db(request).call(
        "start_document", p_actor=user.id, p_title=title, p_license=license.strip(), p_pages=len(pages),
        p_sha256=hashlib.sha256(content).hexdigest(), p_request_id=request.state.request_id)
    worker.submit(new_id, title, found)
    return {"id": new_id, "status": "processing", "pages": len(pages)}


@router.delete("/documents/{document_id}")
def delete_document(request: Request, document_id: RecordId, user: Admin):
    db(request).call("delete_document", p_actor=user.id, p_id=document_id, p_request_id=request.state.request_id)
    return {"id": document_id}


def matches(request: Request, query: str, limit: int, document_id: str | None = None) -> list[dict]:
    try:
        vector = request.app.state.embedder.question(query)
    except Exception as error:  # its files may not have downloaded
        log.exception("Search model failed, request %s", request.state.request_id)
        raise Problem(503, "search_unavailable", "The search model could not be used. Try again in a minute.") from error
    return db(request).call("match_chunks", p_embedding=as_text(vector), p_limit=limit, p_document_id=document_id)


@router.post("/search")
def search(request: Request, body: Search, user: AnyUser):
    """Passages only. No language model is used."""
    return {"items": matches(request, body.query, body.limit, body.document_id)}


@router.get("/conversations")
def conversations(request: Request, user: AnyUser):
    return {"items": db(request).select("conversations", select="id,title,created_at", user_id=f"eq.{user.id}",
                                        order="created_at.desc", limit=50)}


def own_messages(request: Request, conversation_id: UUID, user) -> list[dict]:
    """Only the person who started a conversation can read it."""
    db(request).one("conversations", "conversation", id=f"eq.{conversation_id}", user_id=f"eq.{user.id}", select="id")
    return db(request).select("messages", select="role,content,details,model,created_at",
                              conversation_id=f"eq.{conversation_id}", order="id", limit=500)


@router.get("/conversations/{conversation_id}")
def conversation(request: Request, conversation_id: UUID, user: AnyUser):
    return {"id": str(conversation_id), "messages": own_messages(request, conversation_id, user)}


@router.post("/assistant/ask")
def ask(request: Request, body: Question, user: AnyUser):
    llm = request.app.state.llm
    if llm is None:
        raise Problem(503, "no_llm", "The assistant needs a Groq key. Add GROQ_API_KEY to the app's secrets. Until "
                                     "then, you can search the manuals in the Knowledge Center.")
    history = own_messages(request, body.conversation_id, user) if body.conversation_id else []
    question, rewriting = assistant.standalone(llm, body.question, history)
    records, asset, notes = machine_records.find(db(request), question, body.asset_id)
    found = [m for m in matches(request, question, assistant.PASSAGES) if m["similarity"] >= assistant.FLOOR]
    manuals = [{"kind": "manual", "id": m["document_id"], "chunk_id": m["id"], "title": m["title"], "page": m["page"],
                "text": m["content"]} for m in found]
    sources = [{"number": i, **s} for i, s in enumerate(records + manuals, 1)]
    result, model, tokens = assistant.answer(llm, question, sources)
    cited = {n for s in result["statements"] for n in s["sources"]}
    details = {
        **result, "notes": notes, "searched_for": question if question != body.question else None,
        "machine": asset and {"id": asset["id"], "name": asset["name"]},
        # Without an answer, show what came closest, so that a person can judge it
        "citations": [s for s in sources if s["number"] in cited or (not cited and s["kind"] == "manual")]}
    text = assistant.as_text(result)
    conversation_id = db(request).call(
        "save_exchange", p_actor=user.id, p_conversation_id=body.conversation_id and str(body.conversation_id),
        p_question=body.question, p_answer=text, p_model=model, p_tokens=tokens + rewriting, p_details=details,
        p_chunk_ids=[s["chunk_id"] for s in sources if s["number"] in cited and "chunk_id" in s])
    return {"conversation_id": conversation_id, "answer": text, "model": model, **details}

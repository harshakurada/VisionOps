"""AI Assistant: answers from uploaded manuals and machine records, with their sources."""
import re

import streamlit as st

from visionops.components import empty_state, load, needs_backend, page_header
from visionops.data import ApiError, get_provider

EXAMPLES = ["Why was this machine flagged?", "What safety precautions are required before maintenance?",
            "What was the previous maintenance history?"]
ICONS = {"manual": ":material/description:", "machine": ":material/precision_manufacturing:",
         "inspection": ":material/center_focus_strong:", "incident": ":material/build:"}

provider = get_provider()
page_header("AI Assistant", "Ask about maintenance, or about a machine's inspections and incidents. Every statement "
                            "shows the source it came from.")


def plain(text: str) -> str:
    """Show text from a model or a manual as it is, never as formatting, links or pictures."""
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~$:&])", r"\\\1", text).replace("\n", "  \n")


def show_source(source: dict) -> None:
    page = f", page {source['page']}" if source.get("page") else ""
    with st.expander(f"[{source['number']}] {plain(source['title'])}{page}",
                     icon=ICONS.get(source["kind"], ":material/description:")):
        st.text(source["text"])


def show_answer(message: dict) -> None:
    details = message.get("details") or {}
    for note in details.get("notes") or []:
        st.warning(plain(note), icon=":material/info:")
    if details.get("statements"):
        for statement in details["statements"]:
            marks = "".join(f":gray-badge[{n}]" for n in statement["sources"])
            st.markdown(f"- {plain(statement['text'])} {marks}")
    else:
        st.markdown("**The manuals and records here do not answer this.**")
    if details.get("missing"):
        st.info(f"Not found in the sources: {plain(details['missing'])}", icon=":material/search_off:")
    if details.get("removed"):
        st.caption(f"{details['removed']} statement(s) were removed, because their sources did not support them.")
    sources = details.get("citations") or []
    if sources:
        st.caption("Sources" if details.get("statements") else "The closest passages, for you to judge")
        for source in sources:
            show_source(source)
    facts = [f"About {plain(details['machine']['name'])}"] if details.get("machine") else []
    if details.get("searched_for"):
        facts.append(f"Understood as: {plain(details['searched_for'])}")
    if message.get("model"):
        facts.append(f"Written by {plain(message['model'])}")
    if facts:
        st.caption(" · ".join(facts))


def show_message(message: dict) -> None:
    with st.chat_message(message["role"]):
        if message["role"] == "user":
            st.markdown(plain(message["content"]))
        else:
            show_answer(message)


def start_over() -> None:
    st.session_state.chat, st.session_state.conversation_id = [], None


def open_conversation() -> None:
    chosen = st.session_state.pop("earlier", None)
    if chosen:
        try:
            st.session_state.chat = provider.conversation(chosen["id"])["messages"]
            st.session_state.conversation_id = chosen["id"]
        except ApiError as error:
            st.session_state.chat_error = str(error)


assets = load(provider.assets, "assistant_assets", "Loading machines")
earlier = load(provider.conversations, "conversations", "Loading conversations")
messages = st.session_state.setdefault("chat", [])

machine_place, earlier_place, new_place = st.columns([1.4, 1.4, 0.8], vertical_alignment="bottom")
machine = machine_place.selectbox(
    "About machine", [None, *assets], format_func=lambda a: a["name"] if a else "None in particular",
    help="Adds this machine's inspections and incidents to the sources. You can also name a machine in the question.")
if earlier:
    earlier_place.selectbox("Earlier conversations", earlier, index=None, key="earlier", on_change=open_conversation,
                            format_func=lambda c: f"{c['title']} ({c['created_at'][:10]})", placeholder="Open one")
new_place.button("New conversation", icon=":material/add:", on_click=start_over, disabled=not messages,
                 width="stretch")
if problem := st.session_state.pop("chat_error", None):
    st.error(problem)

example = None
if not messages:
    empty_state("Ask your first question", "For example: How often should the conveyor motor be greased?",
                ":material/forum:")
    with st.container(horizontal=True):
        for text in EXAMPLES:
            if st.button(text, disabled=not (provider.live and (machine or text == EXAMPLES[1])),
                         help="Choose a machine first" if text != EXAMPLES[1] and not machine else None):
                example = text
for message in messages:
    show_message(message)

needs_backend("The assistant")
st.caption("Questions, the passages found and the machine records used are sent to Groq, which runs the language "
           "model. Check the source before you act, and follow your site's safety rules.")
question = st.chat_input("Ask a maintenance question", disabled=not provider.live, max_chars=2000) or example
if question and len(question.strip()) > 1:
    show_message({"role": "user", "content": question})
    try:
        with st.spinner("Reading the manuals and records. The first question can take a minute..."):
            reply = provider.ask(question, st.session_state.get("conversation_id"), machine and machine["id"])
    except ApiError as error:
        st.error(str(error))
    else:
        st.session_state.conversation_id = reply["conversation_id"]
        messages += [{"role": "user", "content": question},
                     {"role": "assistant", "content": reply["answer"], "model": reply.get("model"), "details": reply}]
        st.rerun()

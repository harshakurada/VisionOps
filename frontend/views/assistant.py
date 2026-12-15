"""AI Assistant: answers from uploaded manuals, with page citations."""
import streamlit as st

from visionops.components import empty_state, needs_backend, page_header
from visionops.data import ApiError, get_provider

provider = get_provider()
page_header("AI Assistant", "Ask about maintenance. Answers cite the manual pages they came from.")


def show_message(message: dict) -> None:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        for source in message.get("citations", []):
            st.caption(f":material/description: {source.get('title', 'Document')}, page {source.get('page', '-')}")


messages = st.session_state.setdefault("chat", [])
if not messages:
    empty_state("Ask your first question", "For example: How often should the conveyor motor be greased?",
                ":material/forum:")
for message in messages:
    show_message(message)

needs_backend("The assistant")
question = st.chat_input("Ask a maintenance question", disabled=not provider.live, max_chars=2000)
if question:
    show_message({"role": "user", "content": question})
    try:
        with st.spinner("Searching the manuals..."):
            reply = provider.ask(question, st.session_state.get("conversation_id"))
    except ApiError as error:
        st.error(str(error))
    else:
        st.session_state.conversation_id = reply.get("conversation_id")
        messages += [
            {"role": "user", "content": question},
            {"role": "assistant", "content": reply.get("answer", ""), "citations": reply.get("citations", [])},
        ]
        st.rerun()

if messages and st.button("New conversation", icon=":material/add:"):
    st.session_state.chat = []
    st.session_state.conversation_id = None
    st.rerun()

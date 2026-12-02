"""Interface Streamlit du chatbot. Lancement : uv run streamlit run app.py"""

import json
from collections import Counter

import streamlit as st

from src import registry
from src.agent import get_agent
from src.config import DB_PATH, HTTP_CACHE_MODE, LLM_MODEL
from src.mcp_bridge import MCP_STATUS
from team_bot import answer

st.set_page_config(page_title="Chatbot conformité", page_icon="🛡️", layout="wide")


@st.cache_resource(show_spinner="Chargement des données et des outils…")
def boot():
    return get_agent()


boot()

with st.sidebar:
    st.header("Configuration")
    st.caption(f"Modèle : `{LLM_MODEL}`")
    st.caption(f"Base : `{DB_PATH.name}` · cache : `{HTTP_CACHE_MODE}`")
    st.subheader(f"Outils ({len(registry.TOOLS)})")
    for source, n in sorted(Counter(t.source for t in registry.TOOLS.values()).items()):
        st.caption(f"{source.replace('src.tools.', '')} : {n}")
    for server, status in MCP_STATUS.items():
        st.caption(f"MCP {server} : {status}")
    for module, err in registry.LOAD_ERRORS.items():
        st.error(f"{module} ignoré : {err}")
    if st.button("Nouvelle conversation", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

st.title("🛡️ Chatbot conformité")
st.session_state.setdefault("messages", [])


def render_details(details: dict) -> None:
    if details.get("value"):
        st.markdown(f"**Réponse courte :** `{details['value']}`")
    usage = details.get("usage", {})
    with st.expander(
        f"{len(details.get('tool_calls', []))} outil(s) · {len(details.get('sources', []))} source(s) · "
        f"{details.get('latency_s', 0)} s · {usage.get('prompt_tokens', 0) + usage.get('completion_tokens', 0)} tokens"
    ):
        for call in details.get("tool_calls", []):
            st.markdown(f"**`{call['name']}`**")
            st.code(json.dumps(call["arguments"], ensure_ascii=False, indent=2), language="json")
            st.caption(call["output_preview"])
        if details.get("sources"):
            st.markdown("**Sources**")
            for s in details["sources"]:
                st.markdown(f"- {s}")


for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message.get("details"):
            render_details(message["details"])

if question := st.chat_input("Posez une question de conformité…"):
    history = [{"role": m["role"], "content": m["content"]} for m in st.session_state.messages]
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("Analyse en cours…"):
            result = answer(question, history=history)
        st.markdown(result["answer"])
        render_details(result)
    st.session_state.messages.append({"role": "assistant", "content": result["answer"], "details": result})

"""Streamlit chat UI for the Text-to-SQL agent.

Run:
    python scripts/generate_data.py   # once, to build data/sales.db
    streamlit run streamlit_app.py

Shows, for each question: the generated SQL, the result table, the
automatic Plotly chart, and an expander with the attempt history — the
visible proof of the agent's self-correction loop.
"""
from __future__ import annotations

import os

import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

from app.agent import Text2SQLAgent
from app.llm import GroqLLM

load_dotenv()

st.set_page_config(page_title="Text-to-SQL Data Agent", page_icon="📊", layout="wide")
st.title("📊 Text-to-SQL Data Agent")
st.caption(
    "Posez une question en langage naturel sur la base de ventes : l'agent "
    "génère le SQL, l'exécute en lecture seule et se corrige en cas d'erreur."
)


@st.cache_resource
def get_agent() -> Text2SQLAgent:
    return Text2SQLAgent(llm=GroqLLM(), db_path=os.environ.get("DB_PATH", "data/sales.db"))


if "history" not in st.session_state:
    st.session_state.history = []

for entry in st.session_state.history:
    with st.chat_message("user"):
        st.write(entry["question"])
    with st.chat_message("assistant"):
        _render = entry["result"]
        if _render["sql"]:
            st.code(_render["sql"], language="sql")
        if _render["success"]:
            if _render["rows"]:
                st.dataframe(
                    [dict(zip(_render["columns"], r)) for r in _render["rows"]],
                    use_container_width=True,
                )
            if _render["chart"]:
                st.plotly_chart(go.Figure(_render["chart"]["figure"]),
                                use_container_width=True)
        else:
            st.error(f"Échec après {_render['attempts']} tentatives : {_render['error']}")
        with st.expander(f"Historique des tentatives ({_render['attempts']})"):
            for h in _render["history"]:
                st.markdown(f"**Tentative {h['attempt']}**")
                if h["sql"]:
                    st.code(h["sql"], language="sql")
                if h["error"]:
                    st.warning(h["error"])
                else:
                    st.success("Exécutée avec succès")

question = st.chat_input("Ex. : Quel est le chiffre d'affaires par ville ?")
if question:
    with st.spinner("L'agent réfléchit…"):
        result = get_agent().ask(question)
    st.session_state.history.append({"question": question, "result": result})
    st.rerun()

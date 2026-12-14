"""Casademont Zaragoza Women — match analysis app.

Run from the project folder:
    python3 -m streamlit run app/app.py

Pages: Casademont Zaragoza (home) and Competitors (scout any other team).
"""
import streamlit as st

st.set_page_config(page_title="Zaragoza · Match Analysis", layout="wide")

import core  # noqa: E402
from core import COMPETITIONS, media  # noqa: E402

st.markdown(media.CSS, unsafe_allow_html=True)

pages = [
    st.Page("views/zaragoza.py", title="Casademont Zaragoza", icon=":material/home:", default=True),
    st.Page("views/competitors.py", title="Competitors", icon=":material/travel_explore:"),
]
pg = st.navigation(pages)

COMP = st.sidebar.radio("Competition", list(COMPETITIONS), key="competition")
st.sidebar.caption(f"{COMP} 2026-27 · data: {COMPETITIONS[COMP][2]}")
pg.run()

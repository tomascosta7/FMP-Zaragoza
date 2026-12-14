"""Casademont Zaragoza Women — match analysis app.

Run from the project folder:
    python3 -m streamlit run app/app.py

Pages: Casademont Zaragoza (home) and Competitors (scout any other team).
Look and feel: .streamlit/config.toml (colours, fonts) and app/ui.py (components, chart template).
"""
import streamlit as st

st.set_page_config(page_title="Zaragoza · Match Analysis", page_icon=":material/sports_basketball:", layout="wide")

import core  # noqa: E402
from core import COMPETITIONS, media, ui  # noqa: E402

st.markdown(ui.CSS, unsafe_allow_html=True)

crest = media._find(media.ASSETS / "teams", ["casademont-zaragoza"])
if crest:
    st.logo(str(crest), size="large")

pages = [
    st.Page("views/zaragoza.py", title="Casademont Zaragoza", icon=":material/home:", default=True),
    st.Page("views/competitors.py", title="Competitors", icon=":material/travel_explore:"),
    st.Page("views/player.py", title="Player", icon=":material/person:", url_path="player", visibility="hidden"),
]
pg = st.navigation(pages)

st.sidebar.markdown("**Competition**")
qp_comp = st.query_params.get("comp")  # links to a player / team carry the competition
COMP = st.sidebar.segmented_control("Competition", list(COMPETITIONS), key="competition",
                                    default=qp_comp if qp_comp in COMPETITIONS else "LF Endesa",
                                    label_visibility="collapsed")
COMP = COMP or "LF Endesa"  # the segmented control can be clicked off
st.sidebar.caption(f"2026-27 · data: {COMPETITIONS[COMP][2]}")
pg.run()

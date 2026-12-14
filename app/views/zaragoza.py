"""Home page: everything about Casademont Zaragoza (banner, KPIs, next match, standings, analysis tabs)."""
import pandas as pd
import streamlit as st

from core import COMPETITIONS, DEFAULT_TEAM, load, next_games, render_team, season_table, standings, ui

COMP = st.session_state.get("competition") or "LF Endesa"
TEAM = DEFAULT_TEAM


def scout(opp: str):
    st.session_state["competitor"] = opp


def norm(t: str) -> str:
    return " ".join(str(t).upper().split())


def when_txt(g) -> str:
    if isinstance(g.get("scheduled"), str) and g["scheduled"]:
        parts = g["scheduled"].split()
        return f"{parts[0].title()[:3]} {' '.join(parts[1:])}"
    return g["date"].strftime("%a %d %b %Y")


def intro():
    _, tg, *_ = load(COMP)
    table, title = standings(COMP, tg)
    season = season_table(tg)
    pos = {norm(t): p for t, p in zip(table["Team"], table["Pos"])}
    up = next_games(COMP, n=5)

    left, right = st.columns([1, 1.45], gap="large")
    with left:
        st.markdown(ui.section("Next match"), unsafe_allow_html=True)
        if up.empty:
            st.info("Upcoming EuroLeague Women fixtures are not in the data yet (next game TBC)."
                    if COMP == "EuroLeague Women" else "No games left in the calendar.")
        else:
            g = up.iloc[0]
            opp = g["opp"]
            a, b = season.loc[TEAM], season.loc[opp]
            rows = [("Net rating", f"{a.Net:+.1f}", f"{b.Net:+.1f}", a.Net >= b.Net),
                    ("Off. rating", f"{a.ORtg:.1f}", f"{b.ORtg:.1f}", a.ORtg >= b.ORtg),
                    ("Def. rating", f"{a.DRtg:.1f}", f"{b.DRtg:.1f}", a.DRtg <= b.DRtg),
                    ("eFG%", f"{100 * a['eFG%']:.1f}", f"{100 * b['eFG%']:.1f}", a["eFG%"] >= b["eFG%"]),
                    ("Turnover %", f"{100 * a['TOV%']:.1f}", f"{100 * b['TOV%']:.1f}", a["TOV%"] <= b["TOV%"]),
                    ("Position", f"{pos.get(norm(TEAM), '–')}", f"{pos.get(norm(opp), '–')}",
                     pos.get(norm(TEAM), 99) <= pos.get(norm(opp), 99))]
            days = (g["date"].normalize() - pd.Timestamp.now().normalize()).days if pd.notna(g["date"]) else None
            st.markdown(ui.next_match(TEAM, opp, g["home_game"], when_txt(g), days, g["round"], COMP, rows),
                        unsafe_allow_html=True)
            if st.button(f"Scout {opp.title()}", key=f"scout_{g['game_id']}", type="primary", width="stretch",
                         icon=":material/travel_explore:", on_click=scout, args=(opp,)):
                st.switch_page("views/competitors.py")
            if len(up) > 1:
                st.markdown(ui.section("Upcoming"), unsafe_allow_html=True)
                with st.container(border=True):
                    for i, (_, g) in enumerate(up.iloc[1:].iterrows()):
                        opp = g["opp"]
                        net = season["Net"].get(opp)
                        info = f"#{pos.get(norm(opp), '–')} in the table · Net {net:+.1f}" if pd.notna(net) else ""
                        c1, c2 = st.columns([3.2, 1], vertical_alignment="center")
                        c1.markdown(ui.upcoming_row(opp, g["home_game"], when_txt(g), g["round"], info),
                                    unsafe_allow_html=True)
                        if c2.button("Scout", key=f"scout_{g['game_id']}", width="stretch",
                                     on_click=scout, args=(opp,)):
                            st.switch_page("views/competitors.py")
                        if i < len(up) - 2:
                            st.markdown('<hr style="margin:4px 0;border-color:#F1ECEA">', unsafe_allow_html=True)
    with right:
        st.markdown(ui.section("Standings", title), unsafe_allow_html=True)
        st.markdown(ui.standings_table(table, TEAM), unsafe_allow_html=True)
        st.caption("Computed from the play-by-play data (wins, then point differential); "
                   "official tie-breakers not applied.")


# record in the other competition for the banner
chips = []
for other in COMPETITIONS:
    if other != COMP:
        _, otg, *_ = load(other)
        o = season_table(otg)
        if TEAM in o.index:
            chips.append((other.replace("EuroLeague Women", "EuroLeague"), f"{int(o.loc[TEAM, 'W'])}-{int(o.loc[TEAM, 'L'])}"))

render_team(COMP, TEAM, intro, chips=chips, home=True)

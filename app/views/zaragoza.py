"""Home page: everything about Casademont Zaragoza (KPIs, next games, standings, analysis tabs)."""
import pandas as pd
import streamlit as st

from core import DEFAULT_TEAM, load, media, next_games, render_team, season_table, standings

COMP = st.session_state.get("competition", "LF Endesa")
TEAM = DEFAULT_TEAM


def scout(opp: str):
    st.session_state["competitor"] = opp


def intro():
    _, tg, *_ = load(COMP)
    table, title = standings(COMP, tg)
    season = season_table(tg)
    pos = table.assign(T=table["Team"].str.upper()).set_index("T")["Pos"].to_dict()

    left, right = st.columns([1, 1.55], gap="large")
    with left:
        st.subheader("Next games")
        up = next_games(COMP)
        if up.empty:
            st.info("Upcoming EuroLeague Women fixtures are not in the data yet (next game TBC)."
                    if COMP == "EuroLeague Women" else "No games left in the calendar.")
        for _, g in up.iterrows():
            opp = g["opp"]
            with st.container(border=True):
                c1, c2, c3 = st.columns([0.6, 2.3, 1.1], vertical_alignment="center")
                c1.markdown(media.img(media.team_crest(opp), "", opp.title()).replace(
                    "<img ", '<img style="width:46px;height:52px;object-fit:contain" '), unsafe_allow_html=True)
                when = g["scheduled"].title() if isinstance(g.get("scheduled"), str) else g["date"].strftime("%a %d %b %Y")
                net = season["Net"].get(opp)
                stats = f"#{pos.get(opp, '–')} in the table · Net {net:+.1f}" if pd.notna(net) else ""
                c2.markdown(f"**{'vs' if g['home_game'] else '@'} {opp.title()}**  \n"
                            f"<span style='color:#6B7280;font-size:.85rem'>R{g['round']} · {when}<br>{stats}</span>",
                            unsafe_allow_html=True)
                if c3.button("Scout", help="Open this opponent in Competitors", key=f"scout_{g['game_id']}", width="stretch",
                             on_click=scout, args=(opp,)):
                    st.switch_page("views/competitors.py")
    with right:
        st.subheader("Standings")
        st.caption(title + " · computed from the play-by-play data")

        view = table.copy()
        view["Team"] = ["► " + t if t.upper() == TEAM else t for t in view["Team"]]
        st.dataframe(view, hide_index=True, width="stretch",
                     height=min(36 * len(table) + 40, 620), column_config={
                         "Pos": st.column_config.NumberColumn("#", width=36),
                         "Crest": st.column_config.ImageColumn("", width=40),
                         "Team": st.column_config.TextColumn(width=175),
                         "Last 5": st.column_config.TextColumn(width=62),
                         "G": None,
                         "W": st.column_config.NumberColumn(width=40), "L": st.column_config.NumberColumn(width=40),
                         "Win%": st.column_config.NumberColumn(format="%.0f%%", width=58),
                         "+/-": st.column_config.NumberColumn("+/-", format="%+.1f", width=58, help="Point differential per game"),
                         "Net": st.column_config.NumberColumn(format="%+.1f", width=58)})
    st.divider()
    st.subheader("Team analysis")


render_team(COMP, TEAM, intro)

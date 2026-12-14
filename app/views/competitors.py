"""Competitors: scout any other team of the competition and build a scouting report."""
import pandas as pd
import streamlit as st

from core import (DEFAULT_TEAM, league_profile, load, media, next_games, phase_table, player_url, render_team,
                  season_table, ui)

COMP = st.session_state.get("competition") or "LF Endesa"
_, tg, poss, players, _ = load(COMP)
season = season_table(tg)
teams = sorted(t for t in season.index if t != DEFAULT_TEAM)
if st.session_state.get("competitor") not in teams:
    st.session_state.pop("competitor", None)
    if st.query_params.get("team") in teams:  # coming back from a player page
        st.session_state["competitor"] = st.query_params["team"]

st.sidebar.markdown("**Scout a team**")
team = st.sidebar.selectbox("Team", teams, key="competitor", format_func=lambda t: t.title(),
                            label_visibility="collapsed")
st.sidebar.markdown(f'<div class="zb-side-team">{media.img(media.team_crest(team))}<b>{team.title()}</b></div>',
                    unsafe_allow_html=True)


def report():
    """First version of the scouting report: built only from what is already computed."""
    prof = league_profile(season, team).sort_values("percentile", ascending=False)
    off = phase_table(poss, poss, team, "off", False)
    dfn = phase_table(poss, poss, team, "def", False)
    tp = poss[poss["off_team"] == team].assign(lic=lambda d: d["off_lineup"].str.split("-")).explode("lic")
    top = tp["lic"].value_counts().head(5)
    names = players.set_index("license")["player"].to_dict()

    def bars(df):
        return ui.pct_bars([(r["label"], r["value_fmt"], r["percentile"], f"#{r['rank']}/{r['n']}")
                            for _, r in df.iterrows()])

    b = off.sort_values("PPP_diff", ascending=False).iloc[0]
    w = dfn.sort_values("PPP_diff", ascending=False).iloc[0]
    chips = "".join(f'<a class="mx-chip" href="{player_url(l, COMP)}" target="_self">'
                    f'{media.img(media.player_photo(names.get(l, "?"), team, l))}'
                    f'{media.short_name(names.get(l, l))}</a>' for l in top.index)
    st.markdown(f'''<div class="zb-report">
<div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:28px">
<div><h5>Strengths</h5>{bars(prof.head(4))}</div>
<div><h5>Weaknesses</h5>{bars(prof.tail(4).iloc[::-1])}</div>
<div><h5>Game phases</h5>
<div class="zb-phase"><span>Most dangerous attack</span><b>{b["phase"]}</b>
<small>{b["team_PPP"]:.2f} PPP · {b["PPP_diff"]:+.2f} vs league</small></div>
<div class="zb-phase"><span>Weakest defense</span><b>{w["phase"]}</b>
<small>{w["team_PPP"]:.2f} PPP allowed · {w["PPP_diff"]:+.2f} vs league</small></div></div></div>
<h5 style="margin-top:6px">Most used players</h5><div class="mx-strip">{chips}</div>
<div style="color:#7A6E72;font-size:.8rem">First version, generated from the season data (all games). The full
pre-game report (matchups, game plan, keys to the game) comes later.</div></div>''', unsafe_allow_html=True)


def intro():
    st.markdown(ui.section("Scouting report", "Season summary of this opponent"), unsafe_allow_html=True)
    if st.toggle("Show scouting report", key="show_report", value=True):
        report()


chips = []
up = next_games(COMP, n=30)
nxt = up[up["opp"] == team]
if not nxt.empty and pd.notna(nxt["date"].iloc[0]):
    chips.append(("Next vs Zaragoza", nxt["date"].iloc[0].strftime("%d %b")))
render_team(COMP, team, intro, chips=chips)

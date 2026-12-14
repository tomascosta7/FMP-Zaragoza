"""Competitors: scout any other team of the competition and build a scouting report."""
import streamlit as st

from core import DEFAULT_TEAM, league_profile, load, media, phase_table, render_team, season_table

COMP = st.session_state.get("competition", "LF Endesa")
_, tg, poss, players, _ = load(COMP)
season = season_table(tg)
teams = sorted(t for t in season.index if t != DEFAULT_TEAM)
if st.session_state.get("competitor") not in teams:
    st.session_state.pop("competitor", None)

st.sidebar.markdown("**Scout a team**")
team = st.sidebar.selectbox("Team", teams, key="competitor", format_func=lambda t: t.title())
st.sidebar.markdown(f'<div class="mx-side">{media.img(media.team_crest(team))}<b>{team.title()}</b></div>',
                    unsafe_allow_html=True)


def report():
    """First version of the scouting report: built only from what is already computed."""
    prof = league_profile(season, team).sort_values("percentile", ascending=False)
    off = phase_table(poss, poss, team, "off", False)
    dfn = phase_table(poss, poss, team, "def", False)
    tp = poss[poss["off_team"] == team].assign(lic=lambda d: d["off_lineup"].str.split("-")).explode("lic")
    top = tp["lic"].value_counts().head(5)
    names = players.set_index("license")["player"].to_dict()

    st.markdown(f"#### Scouting report · {team.title()}")
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**Strengths**")
        for _, r in prof.head(3).iterrows():
            st.markdown(f"- {r['label']}: {r['value_fmt']} (#{r['rank']} of {r['n']})")
    with c2:
        st.markdown("**Weaknesses**")
        for _, r in prof.tail(3).iloc[::-1].iterrows():
            st.markdown(f"- {r['label']}: {r['value_fmt']} (#{r['rank']} of {r['n']})")
    with c3:
        st.markdown("**Game phases**")
        b = off.sort_values("PPP_diff", ascending=False).iloc[0]
        w = dfn.sort_values("PPP_diff", ascending=False).iloc[0]
        st.markdown(f"- Most dangerous: {b['phase']} ({b['team_PPP']:.2f} PPP, {b['PPP_diff']:+.2f} vs league)")
        st.markdown(f"- Weakest defense: {w['phase']} ({w['team_PPP']:.2f} PPP allowed, {w['PPP_diff']:+.2f})")
    chips = "".join(f'<div class="mx-chip">{media.img(media.player_photo(names.get(l, "?"), team, l))}'
                    f'{media.short_name(names.get(l, l))}</div>' for l in top.index)
    st.markdown("**Most used players** (offensive possessions on court)")
    st.markdown(f'<div class="mx-strip">{chips}</div>', unsafe_allow_html=True)
    st.caption("First version, generated from the season data (all games). The full pre-game report "
               "(matchups, game plan, keys to the game) comes later.")


def intro():
    if st.toggle("Scouting report", key="show_report", help="Generate a short report on this team"):
        with st.container(border=True):
            report()
    st.divider()


render_team(COMP, team, intro)

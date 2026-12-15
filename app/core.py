"""Shared data, helpers and the team analysis view used by every page of the app."""
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from court import HALF, WIDTH, plotly_court_shapes  # noqa: E402
from metrics import context_points, league_profile, lineup_ratings, phase_table, season_table  # noqa: E402
from shots import ZONES, add_court_coords, zone_table  # noqa: E402
import media  # noqa: E402
import player_bio  # noqa: E402
import ui  # noqa: E402

COMPETITIONS = {  # label -> (data folder, calendar file, data source)
    "LF Endesa": ("feb", "calendar_2026.csv", "FEB Livescore"),
    "EuroLeague Women": ("fiba", "calendar.csv", "FIBA (fiba.basketball)"),
}
DEFAULT_TEAM = "CASADEMONT ZARAGOZA"
C_TEAM, C_LEAGUE, C_MISS = ui.RED, ui.LEAGUE, "#C9BEC1"



# ---------------------------------------------------------------- data
@st.cache_data
def load(comp: str):
    folder, cal_file, _ = COMPETITIONS[comp]
    DATA = ROOT / "data" / "processed" / folder
    games = pd.read_csv(DATA / "games.csv", dtype=str)
    tg = pd.read_csv(DATA / "team_games.csv", dtype={"game_id": str})
    poss = pd.read_csv(DATA / "possessions.csv", dtype={"game_id": str, "off_lineup": str, "def_lineup": str})
    players = pd.read_csv(DATA / "players.csv", dtype={"license": str})
    cal = pd.read_csv(DATA / cal_file, dtype={"game_id": str})
    shots = pd.concat([pd.read_csv(f, dtype={"game_id": str}) for f in sorted(DATA.glob("*_shots.csv"))],
                      ignore_index=True)
    shots = add_court_coords(shots)
    rounds = cal.set_index("game_id")["round"].to_dict()
    tg["round"] = tg["game_id"].map(rounds)
    shots["round"] = shots["game_id"].map(rounds)
    players["number"] = players["license"].map(jersey_numbers(DATA))
    return games, tg, poss, players, shots


def jersey_numbers(DATA: Path) -> dict:
    """Licence -> shirt number, from the FEB box scores (FIBA data has no numbers: initials only)."""
    box = sorted(DATA.glob("*_boxscore.csv"))
    if not box:
        return {}
    b = pd.concat([pd.read_csv(f, usecols=["id", "no"], dtype=str) for f in box]).dropna()
    pbp = pd.concat([pd.read_csv(f, usecols=["idPlayer", "idLicense"], dtype=str)
                     for f in sorted(DATA.glob("*_pbp.csv"))]).dropna().drop_duplicates()
    m = pbp.merge(b.drop_duplicates(), left_on="idPlayer", right_on="id")
    return m.groupby("idLicense")["no"].agg(lambda x: x.mode().iat[0]).to_dict()


@st.cache_data
def load_calendar(comp: str) -> pd.DataFrame:
    folder, cal_file, _ = COMPETITIONS[comp]
    cal = pd.read_csv(ROOT / "data" / "processed" / folder / cal_file, dtype=str)
    cal["played"] = cal["played"].astype(str).str.lower() == "true"
    cal["date"] = pd.to_datetime(cal["date"], errors="coerce")
    return cal


@st.cache_data
def load_games(comp: str) -> pd.DataFrame:
    folder = COMPETITIONS[comp][0]
    return pd.read_csv(ROOT / "data" / "processed" / folder / "games.csv", dtype=str)


def standings(comp: str, tg: pd.DataFrame, team: str = DEFAULT_TEAM):
    """League table built from our own team-game data. EuroLeague Women: the team's regular-season group."""
    t, title = tg, f"{comp} · regular season"
    if comp == "EuroLeague Women":
        g = load_games(comp)
        g = g[g["round"].str.startswith("Regular Season")]
        mine = g[(g["home"] == team) | (g["away"] == team)]
        if not mine.empty:
            grp = mine["group"].iloc[0]
            t = tg[tg["game_id"].isin(g.loc[g["group"] == grp, "game_id"])]
            title = f"EuroLeague Women · regular season · Group {grp}"
    s = season_table(t)
    agg = t.groupby("team").agg(pf=("pts", "sum"), pa=("opp_pts", "sum"))
    form = (t.assign(_o=pd.to_numeric(t["round"], errors="coerce")).sort_values("_o")
            .groupby("team")["win"].apply(lambda w: "".join("W" if x else "L" for x in w.tail(5))))
    out = pd.DataFrame({"Team": s.index, "G": s["G"], "W": s["W"], "L": s["L"]}, index=s.index)
    out["Win%"] = 100 * out["W"] / out["G"]
    out["+/-"] = (agg["pf"] - agg["pa"]) / out["G"]
    out["Net"] = s["Net"]
    out["Last 5"] = form
    out = out.sort_values(["Win%", "+/-"], ascending=False)
    out.insert(0, "Pos", range(1, len(out) + 1))
    out.insert(1, "Crest", [media.team_crest(x) for x in out["Team"]])
    out["Team"] = out["Team"].str.split().str.join(" ").str.title()
    return out.reset_index(drop=True), title


def next_games(comp: str, team: str = DEFAULT_TEAM, n: int = 4) -> pd.DataFrame:
    cal = load_calendar(comp)
    up = cal[~cal["played"] & ((cal["home"] == team) | (cal["away"] == team))].sort_values("date").head(n).copy()
    up["home_game"] = up["home"] == team
    up["opp"] = up["away"].where(up["home_game"], up["home"])
    return up


@st.cache_data(show_spinner="Building player stats (first run only)…")
def load_player_games(comp: str) -> pd.DataFrame:
    """Player box scores per game (src/player_stats.py); rebuilt when the possessions are newer."""
    import player_stats
    folder = COMPETITIONS[comp][0]
    data = ROOT / "data" / "processed" / folder
    f = data / "player_games.csv"
    if not f.exists() or f.stat().st_mtime < (data / "possessions.csv").stat().st_mtime:
        player_stats.build(folder)
    return pd.read_csv(f, dtype={"game_id": str, "license": str, "team_id": str})


@st.cache_data
def player_table(comp: str) -> pd.DataFrame:
    """Season line of every player with her name and team (one row per player, main team)."""
    import player_stats
    _, tg, _, players, _ = load(comp)
    sp = player_stats.season_players(load_player_games(comp))
    names = players.drop_duplicates("license").set_index("license")
    tid = tg.drop_duplicates("team_id").assign(team_id=lambda d: d["team_id"].astype(str)).set_index("team_id")["team"]
    sp["player"] = sp["license"].map(names["player"])
    sp["team"] = sp["team_id"].astype(str).map(tid)
    sp["number"] = sp["license"].map(names["number"])
    return sp.sort_values("min", ascending=False).drop_duplicates("license").reset_index(drop=True)


def player_url(lic, comp: str) -> str:
    from urllib.parse import quote
    return f"./player?pid={lic}&comp={quote(comp)}"


def render_team(COMP: str, team: str, intro=None, chips=None, home: bool = False):
    """Header, KPIs and analysis tabs of one team (used by both pages).

    intro: optional function drawn between the KPIs and the tabs.
    chips: extra (label, value) pairs for the banner; home: Zaragoza colours on the banner.
    """
    games, tg, poss, players, shots = load(COMP)
    season = season_table(tg)
    N_TEAMS = len(season)
    PLAYER_INFO = players.set_index("license")[["player", "team", "number"]].to_dict("index")
    TEAM_COLOR = media.team_color(team)

    def player_img(lic: str, cls: str = "", number: bool = True) -> str:
        """Photo (or placeholder) of a player from her licence ID."""
        row = PLAYER_INFO.get(str(lic))
        if row is None:
            return media.img(media.player_photo("?", team), cls)
        num = row["number"] if (number and isinstance(row["number"], str)) else None
        return media.img(media.player_photo(row["player"], row["team"], lic, num), cls,
                         media.short_name(row["player"]))


    my_games = tg[tg["team"] == team].sort_values("round")
    my_games["label"] = [f"R{r} · {'vs' if h else '@'} {o.title()} · {'W' if w else 'L'} {p}-{op}"
                         for r, h, o, w, p, op in zip(my_games["round"], my_games["home"], my_games["opp"],
                                                      my_games["win"], my_games["pts"], my_games["opp_pts"])]
    last_n = st.sidebar.radio("Games", ["All", "Last 5", "Custom"], horizontal=True)
    if last_n == "All":
        sel_games = my_games["game_id"].tolist()
    elif last_n == "Last 5":
        sel_games = my_games["game_id"].tail(5).tolist()
    else:
        pick = st.sidebar.multiselect("Choose games", my_games["label"].tolist(), default=my_games["label"].tolist())
        sel_games = my_games.loc[my_games["label"].isin(pick), "game_id"].tolist()
    st.sidebar.caption(f"{len(sel_games)} of {len(my_games)} games selected")

    # ---------------------------------------------------------------- header
    r = season.loc[team]
    rank = lambda m, asc=False: int(season[m].rank(ascending=asc, method="min")[team])  # noqa: E731
    table, _ = standings(COMP, tg, team)
    pos = int(table.loc[table["Team"].str.upper().str.split().str.join(" ") == " ".join(team.split()), "Pos"].iloc[0])
    form = my_games["win"].tail(5).tolist()
    banner_chips = [("Record", f"{int(r.W)}-{int(r.L)}"), ("Position", f"{pos}<small style='font-size:.9rem'>"
                    f"/{len(table)}</small>")] + list(chips or [])
    st.markdown(ui.banner(team, COMP, banner_chips, form, home), unsafe_allow_html=True)
    sg = my_games.copy()
    kpis = [
        dict(label="Net rating", value=f"{r.Net:+.1f}", rank=rank("Net"), n=N_TEAMS, spark=sg["net"].rolling(3, 1).mean()),
        dict(label="Off. rating", value=f"{r.ORtg:.1f}", rank=rank("ORtg"), n=N_TEAMS,
             spark=sg["ortg"].rolling(3, 1).mean()),
        dict(label="Def. rating", value=f"{r.DRtg:.1f}", rank=rank("DRtg", True), n=N_TEAMS,
             spark=sg["drtg"].rolling(3, 1).mean()),
        dict(label="Pace", value=f"{r.Pace:.1f}", rank=rank("Pace"), n=N_TEAMS, spark=sg["pace40"].rolling(3, 1).mean()),
        dict(label="eFG%", value=f"{100 * r['eFG%']:.1f}%", rank=rank("eFG%"), n=N_TEAMS,
             spark=100 * sg["efg"].rolling(3, 1).mean()),
        dict(label="TOV%", value=f"{100 * r['TOV%']:.1f}%", rank=rank("TOV%", True), n=N_TEAMS,
             spark=100 * sg["tov_pct"].rolling(3, 1).mean()),
    ]
    st.markdown(ui.kpi_cards(kpis), unsafe_allow_html=True)
    st.caption(f"Season values · rank among the {N_TEAMS} {COMP} teams · line = 3-game rolling trend")
    if intro is not None:
        intro()

    st.markdown(ui.section("Team analysis", "Filter games in the sidebar"), unsafe_allow_html=True)
    tab_profile, tab_roster, tab_phases, tab_shots, tab_lineups, tab_games = st.tabs(
        ["Profile", "Roster", "Game phases", "Shooting", "Lineups", "Game log"])

    # ---------------------------------------------------------------- roster
    with tab_roster:
        tp = poss[poss["game_id"].isin(sel_games)]
        on_o = tp[tp["off_team"] == team].assign(lic=lambda d: d["off_lineup"].str.split("-")).explode("lic")
        on_d = tp[tp["def_team"] == team].assign(lic=lambda d: d["def_lineup"].str.split("-")).explode("lic")
        o = on_o.groupby("lic").agg(off_poss=("pts", "size"), pts_for=("pts", "sum"))
        d = on_d.groupby("lic").agg(def_poss=("pts", "size"), pts_against=("pts", "sum"))
        ro = o.join(d, how="outer").fillna(0)
        ro["ORtg"] = 100 * ro["pts_for"] / ro["off_poss"].where(ro["off_poss"] > 0)
        ro["DRtg"] = 100 * ro["pts_against"] / ro["def_poss"].where(ro["def_poss"] > 0)
        ro["Net"] = ro["ORtg"] - ro["DRtg"]
        ro["poss"] = ro["off_poss"] + ro["def_poss"]
        ro = ro[ro.index.isin(players.loc[players["team"] == team, "license"])].sort_values("poss", ascending=False)
        cards = []
        for lic, r_ in ro.iterrows():
            info = PLAYER_INFO.get(str(lic), {})
            num = info.get("number")
            num_txt = f"#{num}" if isinstance(num, str) and num else "&nbsp;"
            net = "–" if (pd.isna(r_.Net) or r_.poss < 50) else f"{r_.Net:+.1f}"
            net_c = ui.MUTED if net == "–" else (ui.GOOD if r_.Net >= 0 else ui.BAD)
            cards.append(f'''<a class="mx-link" href="{player_url(lic, COMP)}" target="_self"><div class="mx-card" style="--tc:{TEAM_COLOR}"><span class="net" style="color:{net_c}">{net}</span>
{player_img(lic, "ph", number=False)}<div class="nm">{media.short_name(info.get("player", lic))}</div><div class="no">{num_txt}</div>
<div class="bi">{player_bio.bio_line(player_bio.bio_by_license(lic)) or "&nbsp;"}</div>
<div class="st"><span><b>{int(r_.poss)}</b>poss</span><span><b>{r_.ORtg:.0f}</b>ORtg</span>
<span><b>{r_.DRtg:.0f}</b>DRtg</span></div></div></a>''')
        st.markdown(f'<div class="mx-grid">{"".join(cards)}</div>', unsafe_allow_html=True)
        st.caption("On-court ratings per 100 possessions in the selected games, sorted by possessions played "
                   "(net rating hidden under 50 possessions). "
                   "Click a player for her full profile.")

    # ---------------------------------------------------------------- profile
    with tab_profile:
        prof = league_profile(season, team).iloc[::-1]
        fig = go.Figure(go.Bar(
            x=prof["percentile"], y=prof["label"], orientation="h",
            marker=dict(color=[ui.tier_color(v) for v in prof["percentile"]], cornerradius=6),
            text=prof["value_fmt"] + "  ·  #" + prof["rank"].astype(str), textposition="outside",
            customdata=prof[["value_fmt", "rank", "n", "league_median_fmt"]],
            hovertemplate="<b>%{y}</b><br>Value: %{customdata[0]}<br>Rank: %{customdata[1]} of %{customdata[2]}"
                          "<br>League median: %{customdata[3]}<br>Percentile: %{x:.0f}<extra></extra>"))
        fig.add_vline(x=50, line_dash="dash", line_color=C_LEAGUE,
                      annotation_text="league median", annotation_position="top right", annotation_font_color=C_LEAGUE)
        fig.update_layout(height=520, margin=dict(l=10, r=30, t=30, b=64),
                          xaxis=dict(range=[0, 125], title=f"Percentile in {COMP} (100 = best)", gridcolor="#EFE9E6",
                                     tickvals=[0, 25, 50, 75, 100]))
        st.plotly_chart(fig, width="stretch", theme=None)
        st.caption("Season totals, all games. Ratings per 100 possessions; possessions built from play-by-play.")

    # ---------------------------------------------------------------- shooting
    with tab_shots:
        s_team = shots[(shots["team_name"] == team) & shots["game_id"].isin(sel_games)]
        names = sorted(s_team["player_name"].dropna().unique())
        f1, f2, f3 = st.columns([2, 1, 1])
        who = f1.multiselect("Players", names, placeholder="All players")
        zone_pick = f2.multiselect("Zones", ZONES, placeholder="All zones")
        result = f3.radio("Result", ["All", "Made", "Missed"], horizontal=True)
        s = s_team
        if who:
            s = s[s["player_name"].isin(who)]
            lic_by_name = players[players["team"] == team].set_index("player")["license"].to_dict()
            chips = "".join(f'<div class="mx-chip">{player_img(lic_by_name.get(n, ""))}{media.short_name(n)}</div>'
                            for n in who)
            st.markdown(f'<div class="mx-strip">{chips}</div>', unsafe_allow_html=True)
        if zone_pick:
            s = s[s["zone"].isin(zone_pick)]
        if result != "All":
            s = s[s["made"] == (1 if result == "Made" else 0)]

        left, right = st.columns([1, 1.1])
        with left:
            court = go.Figure()
            for made, color, name, symbol in [(0, C_MISS, "Missed", "circle-open"), (1, C_TEAM, "Made", "circle")]:
                d = s[s["made"] == made]
                gm = d["game_id"].map(my_games.set_index("game_id")["label"])
                court.add_trace(go.Scattergl(
                    x=d["cx"], y=d["cy"], mode="markers", name=name,
                    marker=dict(color=color, size=8, symbol=symbol, line=dict(width=1, color="white" if made else color)),
                    customdata=pd.DataFrame({"p": d["player_name"].str.title(), "z": d["zone"], "g": gm,
                                             "q": d["quarter"], "t": d["time"], "dist": d["dist_m"].round(1)}),
                    hovertemplate="<b>%{customdata[0]}</b> · " + name.lower() + "<br>%{customdata[1]} · %{customdata[5]} m"
                                  "<br>%{customdata[2]}<br>Q%{customdata[3]} %{customdata[4]}<extra></extra>"))
            court.update_layout(shapes=plotly_court_shapes("#B89F86", 1.6), height=560, plot_bgcolor="#F7EEE2",
                                margin=dict(l=0, r=0, t=30, b=0), legend=dict(orientation="h", y=1.04, x=0),
                                xaxis=dict(range=[-0.3, WIDTH + 0.3], visible=False),
                                yaxis=dict(range=[-0.3, HALF + 0.3], visible=False, scaleanchor="x"))
            st.plotly_chart(court, width="stretch", theme=None)
            fg = s["made"].mean() if len(s) else 0
            st.caption(f"{len(s)} field-goal attempts · FG {fg:.1%} · {s['pts'].sum() / max(len(s), 1):.2f} points per shot")
        with right:
            zt = zone_table(s_team[s_team["player_name"].isin(who)] if who else s_team)
            lt = zone_table(shots)
            bars = go.Figure()
            bars.add_trace(go.Bar(y=ZONES, x=zt["pps"], orientation="h", name="Selection", marker_color=C_TEAM,
                                  customdata=zt[["share", "fg_pct", "fga"]],
                                  hovertemplate="<b>%{y}</b><br>%{x:.2f} pts/shot · FG %{customdata[1]:.1%}"
                                                "<br>%{customdata[0]:.0%} of shots (%{customdata[2]} FGA)<extra>Selection</extra>"))
            bars.add_trace(go.Bar(y=ZONES, x=lt["pps"], orientation="h", name="League", marker_color=C_LEAGUE,
                                  customdata=lt[["share", "fg_pct"]],
                                  hovertemplate="<b>%{y}</b><br>%{x:.2f} pts/shot · FG %{customdata[1]:.1%}"
                                                "<br>%{customdata[0]:.0%} of shots<extra>League</extra>"))
            bars.update_layout(barmode="group", height=560,
                               title=dict(text="Points per shot by zone", y=0.98),
                               margin=dict(l=10, r=30, t=80, b=64), legend=dict(orientation="h", y=1.02, x=0, yanchor="bottom"),
                               yaxis=dict(autorange="reversed"), xaxis=dict(gridcolor="#EFE9E6", title="Points per shot"))
            st.plotly_chart(bars, width="stretch", theme=None)

    # ---------------------------------------------------------------- game phases
    with tab_phases:
        cs = st.columns([2, 2, 3])
        side_label = cs[0].radio("Side", ["Offense", "Defense (allowed)"], horizontal=True, key="phase_side")
        side = "off" if side_label == "Offense" else "def"
        detail = cs[1].toggle("Show sub-phases", key="phase_detail",
                              help="Organized attack split into early offense / half court; set pieces into ATO / inbound")
        team_poss = poss[poss["game_id"].isin(sel_games)]
        # team columns: selected games only; league columns: every game of the competition
        pt = phase_table(team_poss, poss, team, side, detail)

        c1, c2 = st.columns(2)
        fig = go.Figure()
        fig.add_trace(go.Bar(name=team.title(), x=pt["phase"], y=pt["team_PPP"], marker_color=C_TEAM,
                             text=pt["team_PPP"].map("{:.2f}".format), textposition="outside",
                             customdata=pt[["team_poss"]],
                             hovertemplate="%{x}<br>PPP %{y:.2f}<br>%{customdata[0]} possessions<extra></extra>"))
        fig.add_trace(go.Bar(name="League", x=pt["phase"], y=pt["league_PPP"], marker_color=C_LEAGUE,
                             text=pt["league_PPP"].map("{:.2f}".format), textposition="outside",
                             hovertemplate="%{x}<br>League PPP %{y:.2f}<extra></extra>"))
        fig.update_layout(title="Points per possession" + (" allowed" if side == "def" else ""), barmode="group",
                          height=380, margin=dict(l=10, r=30, t=40, b=64),
                          legend=dict(orientation="h", y=-0.15), yaxis=dict(gridcolor="#EFE9E6", rangemode="tozero"))
        c1.plotly_chart(fig, width="stretch", theme=None)

        fig = go.Figure()
        fig.add_trace(go.Bar(name=team.title(), x=pt["phase"], y=100 * pt["team_share"], marker_color=C_TEAM,
                             text=(100 * pt["team_share"]).map("{:.0f}%".format), textposition="outside"))
        fig.add_trace(go.Bar(name="League", x=pt["phase"], y=100 * pt["league_share"], marker_color=C_LEAGUE,
                             text=(100 * pt["league_share"]).map("{:.0f}%".format), textposition="outside"))
        fig.update_layout(title="Share of possessions", barmode="group", height=380,
                          margin=dict(l=10, r=30, t=40, b=64), legend=dict(orientation="h", y=-0.15),
                          yaxis=dict(gridcolor="#EFE9E6", ticksuffix="%", rangemode="tozero"))
        c2.plotly_chart(fig, width="stretch", theme=None)

        show = pt[["phase", "team_poss", "team_share", "team_PPP", "league_PPP", "PPP_diff", "team_eFG%", "team_TOV%"]].copy()
        for c_ in ["team_share", "team_eFG%", "team_TOV%"]:
            show[c_] = 100 * show[c_]
        good = "lower is better" if side == "def" else "higher is better"
        st.dataframe(show, hide_index=True, width="stretch", column_config={
            "phase": "Phase", "team_poss": "Poss", "team_share": st.column_config.NumberColumn("Share", format="%.1f%%"),
            "team_PPP": st.column_config.NumberColumn("PPP", format="%.2f"),
            "league_PPP": st.column_config.NumberColumn("League PPP", format="%.2f"),
            "PPP_diff": st.column_config.NumberColumn(f"vs league ({good})", format="%+.2f"),
            "team_eFG%": st.column_config.NumberColumn("eFG%", format="%.1f%%"),
            "team_TOV%": st.column_config.NumberColumn("TOV%", format="%.1f%%")})
        st.caption("Phase inferred from the play-by-play clock (no ball location): time from the start of the "
                   "possession to its first shot, free-throw trip or turnover. Transition ≤ 8 s · Organized "
                   "(early offense 8–14 s, half court > 14 s) · Set pieces = timeout before the first attempt (ATO) "
                   "or first attempt ≤ 8 s after an inbound (dead-ball turnover or non-shooting foul). "
                   f"League = all {COMP} games. Small samples (set pieces) with caution.")

        st.markdown(ui.section("Points by situation", "per game"), unsafe_allow_html=True)
        cp = context_points(poss)
        mine = context_points(team_poss)
        labels = {"pts_off_to": "Points off turnovers", "transition_pts": "Transition points",
                  "second_chance_pts": "Second-chance points"}
        cols = st.columns(3)
        for i, (k, lab) in enumerate(labels.items()):
            key = k if side == "off" else "opp_" + k
            val = mine.loc[team, key]
            rk = int(cp[key].rank(ascending=(side == "def"), method="min")[team])
            cols[i].metric(f"{lab}{' allowed' if side == 'def' else ''} · #{rk}", f"{val:.1f}",
                           f"{val - cp[key].median():+.1f} vs league median",
                           delta_color="normal" if side == "off" else "inverse")
        st.caption(f"#n = rank among the {N_TEAMS} teams over the whole season; values use the selected games.")

    # ---------------------------------------------------------------- lineups
    with tab_lineups:
        min_poss = st.slider("Minimum possessions (offense + defense)", 10, 200, 30, step=10)
        lu = lineup_ratings(poss[poss["game_id"].isin(sel_games)], team, players, min_poss).sort_values("Net")
        if lu.empty:
            st.info("No lineup reaches that number of possessions in the selected games.")
        else:
            fig = go.Figure(go.Bar(
                x=lu["Net"], y=lu["Lineup"], orientation="h",
                marker=dict(color=[ui.GOOD if v >= 0 else "#DC2626" for v in lu["Net"]], cornerradius=5),
                text=lu["Net"].map("{:+.1f}".format), textposition="outside", cliponaxis=False,
                customdata=lu[["poss", "ORtg", "DRtg"]],
                hovertemplate="<b>%{y}</b><br>Net %{x:+.1f}<br>ORtg %{customdata[1]:.1f} · DRtg %{customdata[2]:.1f}"
                              "<br>%{customdata[0]} possessions<extra></extra>"))
            fig.update_layout(height=max(300, 34 * len(lu) + 80),
                              margin=dict(l=10, r=30, t=10, b=64),
                              xaxis=dict(title="Net rating (per 100 possessions)", gridcolor="#EFE9E6", zeroline=True,
                                         zerolinecolor="#B8A9AE"))
            st.plotly_chart(fig, width="stretch", theme=None)
            st.markdown(ui.section("Best units", "top 3 by net rating"), unsafe_allow_html=True)
            units = ""
            for _, u in lu.sort_values("Net", ascending=False).head(3).iterrows():
                faces = "".join(f'<a href="{player_url(l, COMP)}" target="_self">{player_img(l)}</a>' for l in u["ids"].split("-"))
                col = "#047857" if u["Net"] >= 0 else "#B91C1C"
                units += (f'<div class="mx-unit"><div class="faces">{faces}</div><div class="txt">{u["Lineup"]}<br>'
                          f'<span style="color:#6B7280">{int(u["poss"])} poss · ORtg {u["ORtg"]:.1f} · DRtg {u["DRtg"]:.1f}'
                          f'</span></div><div class="net" style="color:{col}">{u["Net"]:+.1f}</div></div>')
            st.markdown(units, unsafe_allow_html=True)
            st.dataframe(lu.drop(columns="ids").sort_values("poss", ascending=False), hide_index=True, width="stretch", column_config={
                "ORtg": st.column_config.NumberColumn(format="%.1f"), "DRtg": st.column_config.NumberColumn(format="%.1f"),
                "Net": st.column_config.NumberColumn(format="%+.1f"), "poss": "Poss", "off_poss": "Off poss",
                "def_poss": "Def poss"})
            st.caption("Small samples: treat units under ~100 possessions with caution.")

    # ---------------------------------------------------------------- game log
    with tab_games:
        gl = my_games[my_games["game_id"].isin(sel_games)].copy()
        strip = "".join(
            f'<div class="mx-game" style="--rc:{ui.GOOD if w else "#DC2626"}">R{r_} · {"vs" if h else "@"}<br>'
            f'{media.img(media.team_crest(o), "", o.title())}<div class="on">{o.title()}</div><div class="sc">{"W" if w else "L"} '
            f'{p}-{op}</div></div>'
            for r_, h, o, w, p, op in zip(gl["round"], gl["home"], gl["opp"], gl["win"], gl["pts"], gl["opp_pts"]))
        st.markdown(f'<div class="mx-games">{strip}</div>', unsafe_allow_html=True)
        fig = go.Figure()
        fig.add_trace(go.Bar(x=gl["label"], y=gl["net"],
                             marker_color=[C_TEAM if w else C_MISS for w in gl["win"]],
                             customdata=gl[["ortg", "drtg", "poss"]],
                             hovertemplate="<b>%{x}</b><br>Net %{y:+.1f}<br>ORtg %{customdata[0]:.1f} · DRtg %{customdata[1]:.1f}"
                                           "<br>%{customdata[2]} possessions<extra></extra>"))
        fig.update_layout(height=380, margin=dict(l=10, r=30, t=10, b=64),
                          yaxis=dict(title="Net rating", gridcolor="#EFE9E6", zerolinecolor="#B8A9AE"),
                          xaxis=dict(showticklabels=False))
        st.plotly_chart(fig, width="stretch", theme=None)
        show = gl[["label", "poss", "ortg", "drtg", "net", "efg", "tov_pct", "orb_pct", "ftr"]].rename(columns={
            "label": "Game", "poss": "Poss", "ortg": "ORtg", "drtg": "DRtg", "net": "Net", "efg": "eFG%",
            "tov_pct": "TOV%", "orb_pct": "ORB%", "ftr": "FT rate"})
        for col in ["eFG%", "TOV%", "ORB%"]:
            show[col] = 100 * show[col]
        st.dataframe(show, hide_index=True, width="stretch", column_config={
            "ORtg": st.column_config.NumberColumn(format="%.1f"), "DRtg": st.column_config.NumberColumn(format="%.1f"),
            "Net": st.column_config.NumberColumn(format="%+.1f"), "eFG%": st.column_config.NumberColumn(format="%.1f%%"),
            "TOV%": st.column_config.NumberColumn(format="%.1f%%"), "ORB%": st.column_config.NumberColumn(format="%.1f%%"),
            "FT rate": st.column_config.NumberColumn(format="%.3f")})

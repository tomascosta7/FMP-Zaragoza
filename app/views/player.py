"""Player page: full profile of one player (opened by clicking a player anywhere in the app).

URL: /player?pid=<licence>&comp=<competition>
"""
from urllib.parse import quote

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import (C_LEAGUE, C_MISS, DEFAULT_TEAM, HALF, WIDTH, ZONES, load, load_player_games, media,
                  player_table, player_url, plotly_court_shapes, ui, zone_table)
import player_bio  # noqa: E402  (src/ is on the path via core)

COMP = st.session_state.get("competition") or "LF Endesa"
games, tg, poss, players, shots = load(COMP)
pt = player_table(COMP)
pg = load_player_games(COMP)
ref = pt[pt["qualified"]]

pid = str(st.query_params.get("pid", ""))
if pid not in set(pt["license"]):  # unknown / other competition: most-used Zaragoza player
    z = pt[pt["team"] == DEFAULT_TEAM]
    pid = (z if not z.empty else pt)["license"].iloc[0]
p = pt[pt["license"] == pid].iloc[0]
team, name, home = p["team"], media.short_name(p["player"]), p["team"] == DEFAULT_TEAM
color = ui.RED if home else media.team_color(team)
number = p["number"] if isinstance(p["number"], str) else None

# ---------------------------------------------------------------- sidebar: other players of the team
mates = pt[pt["team"] == team]
st.sidebar.markdown("**Player**")
pick = st.sidebar.selectbox("Player", mates["license"].tolist(), index=mates["license"].tolist().index(pid),
                            format_func=lambda l: media.short_name(mates.set_index("license").loc[l, "player"]),
                            label_visibility="collapsed")
if pick != pid:
    st.query_params["pid"] = pick
    st.query_params["comp"] = COMP
    st.rerun()
st.query_params["pid"], st.query_params["comp"] = pid, COMP


# ---------------------------------------------------------------- helpers
def pctl(col: str, higher: bool = True, min_col: str | None = None, min_val: float = 0) -> float | None:
    """Percentile (100 = best) of this player among qualified players."""
    r = ref if min_col is None else ref[ref[min_col] >= min_val]
    v = p[col]
    if pd.isna(v) or r[col].dropna().empty or (min_col and p[min_col] < min_val):
        return None
    vals = r[col].dropna()
    share = (vals < v).mean() + .5 * (vals == v).mean()
    return float(100 * (share if higher else 1 - share))


def rank(col: str, higher: bool = True) -> int | None:
    if not p["qualified"] or pd.isna(p[col]):
        return None
    return int((ref[col] > p[col]).sum() + 1) if higher else int((ref[col] < p[col]).sum() + 1)


f1 = lambda v: "–" if pd.isna(v) else f"{v:.1f}"  # noqa: E731
pc = lambda v: "–" if pd.isna(v) else f"{100 * v:.1f}%"  # noqa: E731

# ---------------------------------------------------------------- banner + KPIs
back = "./" if home else f"./competitors?team={quote(team)}&comp={quote(COMP)}"
photo = media.player_photo(p["player"], team, pid, number)
chips = [("Games", f"{int(p['gp'])}"), ("Minutes", f"{p['min_pg']:.1f}"), ("+/- per game", f"{p['pm_pg']:+.1f}")]
b = player_bio.bio_by_license(pid) or {}
dash = "–"  # unknown, never zero
age = (f"{b['age']}" + (f" (born {b['birth_year']})" if b.get("birth_year") and not b.get("birth_date") else "")
       if b.get("age") else dash)
bio = [("Position", b.get("position_name") or dash), ("Height", f"{b['height_cm']} cm" if b.get("height_cm") else dash),
       ("Age", age), ("Nationality", b.get("nationality") or dash)]
if b.get("weight_kg"):
    bio.insert(2, ("Weight", f"{b['weight_kg']} kg"))
st.markdown(ui.player_banner(photo, name, number, team, COMP, chips, home, back, bio=bio,
                             full_name=b.get("full_name") or ""), unsafe_allow_html=True)

mine = pg[(pg["license"] == pid) & (pg["min"] > 0)].merge(
    tg[["game_id", "team", "opp", "home", "win", "pts", "opp_pts", "round"]].rename(
        columns={"pts": "team_pts", "home": "at_home"}), on="game_id", how="left")
mine = mine[mine["team"] == team].sort_values("round")
mine["reb"] = mine["oreb"] + mine["dreb"]
mine["ts"] = mine["pts"] / (2 * (mine["fga"] + .44 * mine["fta"])).replace(0, np.nan)
roll = lambda c: mine[c].rolling(3, 1).mean()  # noqa: E731
n_ref = len(ref)
kpis = [
    dict(label="Points", value=f1(p["pts_pg"]), rank=rank("pts_pg"), n=n_ref, spark=roll("pts")),
    dict(label="Rebounds", value=f1(p["reb_pg"]), rank=rank("reb_pg"), n=n_ref, spark=roll("reb")),
    dict(label="Assists", value=f1(p["ast_pg"]), rank=rank("ast_pg"), n=n_ref, spark=roll("ast")),
    dict(label="TS%", value=pc(p["ts"]), rank=rank("ts"), n=n_ref, spark=100 * mine["ts"].rolling(3, 1).mean()),
    dict(label="Usage", value=pc(p["usg"]), rank=rank("usg"), n=n_ref),
    dict(label="Net on", value=f"{p['on_net']:+.1f}", rank=rank("on_net"), n=n_ref,
         spark=mine["plus_minus"].rolling(3, 1).mean()),
]
st.markdown(ui.kpi_cards(kpis), unsafe_allow_html=True)
q_txt = (f"rank among the {n_ref} {COMP} players with ≥ 10 min and ≥ 3 games" if p["qualified"]
         else "not ranked: under 10 minutes per game or fewer than 3 games")
st.caption(f"Per game · {q_txt} · line = 3-game rolling trend")

# ---------------------------------------------------------------- profile: radar + stat table
st.markdown(ui.section("Profile", "league percentiles · 100 = best"), unsafe_allow_html=True)
axes = {
    "Scoring": [pctl("pts_p40"), pctl("ts")],
    "Shooting": [pctl("fg3_pct", True, "fg3a", 15), pctl("fg3a_p40")],
    "Playmaking": [pctl("ast_p40"), pctl("ast_pct")],
    "Rebounding": [pctl("oreb_p40"), pctl("dreb_p40")],
    "Defense": [pctl("stl_p40"), pctl("blk_p40"), pctl("on_drtg", False)],
    "Ball security": [pctl("tov_pct", False)],
}
vals = [float(np.nanmean([x for x in v if x is not None])) if any(x is not None for x in v) else 0 for v in axes.values()]
left, right = st.columns([1, 1.25], gap="large")
with left:
    cats = list(axes) + [list(axes)[0]]
    rad = go.Figure()
    rad.add_trace(go.Scatterpolar(r=[50] * len(cats), theta=cats, mode="lines", name="League median",
                                  line=dict(color=C_LEAGUE, dash="dot", width=1.5), hoverinfo="skip"))
    rad.add_trace(go.Scatterpolar(r=vals + [vals[0]], theta=cats, fill="toself", name=name,
                                  line=dict(color=color, width=2.5), fillcolor=color, opacity=.85,
                                  marker=dict(size=7), hovertemplate="%{theta}: %{r:.0f}<extra></extra>"))
    rad.data[1].fillcolor = f"rgba({int(color[1:3], 16)},{int(color[3:5], 16)},{int(color[5:7], 16)},0.22)"
    rad.update_layout(height=470, margin=dict(l=90, r=90, t=40, b=30), showlegend=True,
                      legend=dict(orientation="h", y=-0.05, x=.5, xanchor="center"),
                      polar=dict(bgcolor="rgba(0,0,0,0)",
                                 radialaxis=dict(range=[0, 100], tickvals=[25, 50, 75, 100], gridcolor="#EAE3E0",
                                                 tickfont=dict(size=10, color=ui.MUTED), angle=90),
                                 angularaxis=dict(gridcolor="#EAE3E0", tickfont=dict(size=13, color=ui.INK))))
    st.plotly_chart(rad, width="stretch", theme=None)
    st.caption("Each axis averages the percentiles of its stats (per 40 min and rates). "
               "Shooting % needs ≥ 15 three-point attempts.")
with right:
    groups = [
        ("Scoring", [("Points", f1(p["pts_pg"]), f1(p["pts_p40"]), pctl("pts_p40")),
                     ("2P%", f"{int(p['fgm'] - p['fg3m'])}/{int(p['fga'] - p['fg3a'])}", pc(p["fg2_pct"]),
                      pctl("fg2_pct", True, "fga", 30)),
                     ("3P%", f"{int(p['fg3m'])}/{int(p['fg3a'])}", pc(p["fg3_pct"]), pctl("fg3_pct", True, "fg3a", 15)),
                     ("FT%", f"{int(p['ftm'])}/{int(p['fta'])}", pc(p["ft_pct"]), pctl("ft_pct", True, "fta", 10)),
                     ("eFG%", "", pc(p["efg"]), pctl("efg")), ("TS%", "", pc(p["ts"]), pctl("ts"))]),
        ("Playmaking", [("Assists", f1(p["ast_pg"]), f1(p["ast_p40"]), pctl("ast_p40")),
                        ("AST%", "", pc(p["ast_pct"]), pctl("ast_pct")),
                        ("Turnovers", f1(p["tov_pg"]), f1(p["tov_p40"]), pctl("tov_p40", False)),
                        ("TOV%", "", pc(p["tov_pct"]), pctl("tov_pct", False))]),
        ("Rebounding", [("Offensive", f1(p["oreb_pg"]), f1(p["oreb_p40"]), pctl("oreb_p40")),
                        ("Defensive", f1(p["dreb_pg"]), f1(p["dreb_p40"]), pctl("dreb_p40")),
                        ("Total", f1(p["reb_pg"]), f1(p["reb_p40"]), pctl("reb_p40"))]),
        ("Defense & usage", [("Steals", f1(p["stl_pg"]), f1(p["stl_p40"]), pctl("stl_p40")),
                             ("Blocks", f1(p["blk_pg"]), f1(p["blk_p40"]), pctl("blk_p40")),
                             ("Fouls", f1(p["pf_pg"]), f1(p["pf_p40"]), pctl("pf_p40", False)),
                             ("Usage", "", pc(p["usg"]), pctl("usg")),
                             ("3PA rate", "", pc(p["three_rate"]), pctl("three_rate")),
                             ("FT rate", "", pc(p["ft_rate"]), pctl("ft_rate"))]),
    ]
    st.markdown(ui.stat_table(groups), unsafe_allow_html=True)

# ---------------------------------------------------------------- shooting
st.markdown(ui.section("Shooting", "every field-goal attempt of the season"), unsafe_allow_html=True)
s = shots[(shots["player_name"] == p["player"]) & (shots["team_name"] == team)]
lft, rgt = st.columns([1, 1.1], gap="large")
with lft:
    court = go.Figure()
    for made, col, lab, sym in [(0, C_MISS, "Missed", "circle-open"), (1, color, "Made", "circle")]:
        d = s[s["made"] == made]
        court.add_trace(go.Scattergl(x=d["cx"], y=d["cy"], mode="markers", name=lab,
                                     marker=dict(color=col, size=9, symbol=sym,
                                                 line=dict(width=1, color="white" if made else col)),
                                     customdata=d[["zone", "dist_m"]].round(1),
                                     hovertemplate="%{customdata[0]} · %{customdata[1]} m<extra>" + lab + "</extra>"))
    court.update_layout(shapes=plotly_court_shapes("#B89F86", 1.6), height=520, plot_bgcolor="#F7EEE2",
                        margin=dict(l=0, r=0, t=30, b=0), legend=dict(orientation="h", y=1.05, x=0),
                        xaxis=dict(range=[-0.3, WIDTH + 0.3], visible=False),
                        yaxis=dict(range=[-0.3, HALF + 0.3], visible=False, scaleanchor="x"))
    st.plotly_chart(court, width="stretch", theme=None)
    st.caption(f"{len(s)} attempts · FG {s['made'].mean() if len(s) else 0:.1%} · "
               f"{s['pts'].sum() / max(len(s), 1):.2f} points per shot")
with rgt:
    zt, lt = zone_table(s), zone_table(shots)
    zb = go.Figure()
    zb.add_trace(go.Bar(y=ZONES, x=zt["pps"], orientation="h", name=name, marker=dict(color=color, cornerradius=5),
                        customdata=zt[["share", "fg_pct", "fga"]],
                        text=[f"{v:.2f}" if pd.notna(v) else "" for v in zt["pps"]], textposition="outside",
                        hovertemplate="<b>%{y}</b><br>%{x:.2f} pts/shot · FG %{customdata[1]:.1%}"
                                      "<br>%{customdata[0]:.0%} of her shots (%{customdata[2]} FGA)<extra></extra>"))
    zb.add_trace(go.Bar(y=ZONES, x=lt["pps"], orientation="h", name="League", marker=dict(color=C_LEAGUE, cornerradius=5),
                        hovertemplate="<b>%{y}</b><br>League %{x:.2f} pts/shot<extra></extra>"))
    zb.update_layout(barmode="group", height=330, title="Points per shot by zone", margin=dict(l=10, r=30, t=60, b=30),
                     legend=dict(orientation="h", y=1.12, x=0), yaxis=dict(autorange="reversed"))
    st.plotly_chart(zb, width="stretch", theme=None)
    mix = go.Figure(go.Bar(x=ZONES, y=100 * zt["share"].fillna(0), marker=dict(color=color, cornerradius=5),
                           text=[f"{v:.0f}%" for v in 100 * zt["share"].fillna(0)], textposition="outside",
                           hovertemplate="%{x}: %{y:.0f}% of her shots<extra></extra>"))
    mix.add_trace(go.Scatter(x=ZONES, y=100 * lt["share"], mode="markers", name="League",
                             marker=dict(color=C_LEAGUE, size=11, symbol="line-ew-open", line=dict(width=3)),
                             hovertemplate="League %{y:.0f}%<extra></extra>"))
    mix.update_layout(height=230, title="Shot diet", showlegend=False, margin=dict(l=10, r=10, t=50, b=30),
                      yaxis=dict(ticksuffix="%", rangemode="tozero"))
    st.plotly_chart(mix, width="stretch", theme=None)

# ---------------------------------------------------------------- game log
st.markdown(ui.section("Game log", "game by game"), unsafe_allow_html=True)
mine["lbl"] = [f"R{r} {'vs' if h else '@'} {' '.join(o.split()).title()}" for r, h, o in zip(mine["round"], mine["at_home"], mine["opp"])]
gl = go.Figure()
gl.add_trace(go.Bar(x=mine["lbl"], y=mine["pts"], name="Points", marker=dict(
    color=[color if w else "#D9CDD0" for w in mine["win"]], cornerradius=5),
    text=mine["pts"].astype(int), textposition="outside",
    customdata=mine[["min", "reb", "ast", "team_pts", "opp_pts"]],
    hovertemplate="<b>%{x}</b><br>%{y} pts · %{customdata[1]} reb · %{customdata[2]} ast<br>"
                  "%{customdata[0]:.0f} min · final %{customdata[3]}-%{customdata[4]}<extra></extra>"))
gl.add_trace(go.Scatter(x=mine["lbl"], y=mine["plus_minus"], name="+/- on court", yaxis="y2", mode="lines+markers",
                        line=dict(color=ui.MAROON, width=2), marker=dict(size=7),
                        hovertemplate="+/- %{y:+d}<extra></extra>"))
gl.update_layout(height=360, margin=dict(l=10, r=10, t=30, b=10), legend=dict(orientation="h", y=1.12, x=0),
                 xaxis=dict(showticklabels=False), yaxis=dict(title="Points", rangemode="tozero"),
                 yaxis2=dict(title="+/-", overlaying="y", side="right", showgrid=False, zeroline=True,
                             tickformat="+.0f", zerolinecolor="#D6CCC8"))
st.plotly_chart(gl, width="stretch", theme=None)
log = mine.assign(
    Game=mine["lbl"], Result=[f"{'W' if w else 'L'} {a}-{b}" for w, a, b in zip(mine["win"], mine["team_pts"], mine["opp_pts"])],
    MIN=mine["min"].round(0).astype(int), FG=[f"{int(a)}/{int(b)}" for a, b in zip(mine["fgm"], mine["fga"])],
    **{"3P": [f"{int(a)}/{int(b)}" for a, b in zip(mine["fg3m"], mine["fg3a"])]},
    FT=[f"{int(a)}/{int(b)}" for a, b in zip(mine["ftm"], mine["fta"])])
log = log[["Game", "Result", "MIN", "pts", "reb", "ast", "stl", "blk", "tov", "FG", "3P", "FT", "plus_minus"]].rename(
    columns={"pts": "PTS", "reb": "REB", "ast": "AST", "stl": "STL", "blk": "BLK", "tov": "TOV", "plus_minus": "+/-"})
st.dataframe(log.iloc[::-1], hide_index=True, width="stretch", height=38 + 35 * len(log),
             column_config={"+/-": st.column_config.NumberColumn(format="%+d")})

# ---------------------------------------------------------------- on / off and partners
st.markdown(ui.section("On / off court", "team ratings per 100 possessions"), unsafe_allow_html=True)
tp = poss[(poss["off_team"] == team) | (poss["def_team"] == team)]
tp = tp[tp["game_id"].isin(mine["game_id"])]
lu = np.where(tp["off_team"] == team, tp["off_lineup"], tp["def_lineup"])
on_mask = pd.Series([pid in str(x).split("-") for x in lu], index=tp.index)


def ratings(d: pd.DataFrame) -> dict:
    o, df_ = d[d["off_team"] == team], d[d["def_team"] == team]
    ortg = 100 * o["pts"].sum() / max(len(o), 1)
    drtg = 100 * df_["pts"].sum() / max(len(df_), 1)
    return {"ORtg": ortg, "DRtg": drtg, "Net": ortg - drtg, "poss": len(d)}


st.markdown(ui.onoff_cards(ratings(tp[on_mask]), ratings(tp[~on_mask])), unsafe_allow_html=True)

ca, cb = st.columns([1, 1], gap="large")
with ca:
    st.markdown(ui.section("Best partners", "net rating with both on court · min. 60 possessions"),
                unsafe_allow_html=True)
    together = tp[on_mask].assign(lu=pd.Series(lu, index=tp.index)[on_mask])
    rows = []
    for mate in mates["license"]:
        if mate == pid:
            continue
        d = together[together["lu"].astype(str).str.split("-").apply(lambda x: mate in x)]
        if len(d) >= 60:
            rows.append((mate, len(d), ratings(d)["Net"]))
    rows = sorted(rows, key=lambda r: -r[2])[:5]
    html = "".join(
        f'<div class="zb-duo"><a href="{player_url(m, COMP)}" target="_self">'
        f'{media.img(media.player_photo(mates.set_index("license").loc[m, "player"], team, m))}</a>'
        f'<div><a href="{player_url(m, COMP)}" target="_self">{media.short_name(mates.set_index("license").loc[m, "player"])}'
        f'</a><small>{n} possessions together</small></div>'
        f'<b style="color:{ui.GOOD if net >= 0 else ui.BAD}">{net:+.1f}</b></div>' for m, n, net in rows)
    st.markdown(f'<div class="zb-report">{html or "Not enough possessions yet."}</div>', unsafe_allow_html=True)
with cb:
    st.markdown(ui.section("Points by game phase", "share of her points vs league players"), unsafe_allow_html=True)
    cols = {"Offensive transition": "pts_transition", "Organized attack": "pts_organized", "Set pieces": "pts_set_pieces"}
    her = np.array([p[c] for c in cols.values()], dtype=float)
    lg = np.array([ref[c].sum() for c in cols.values()], dtype=float)
    ph = go.Figure()
    ph.add_trace(go.Bar(x=list(cols), y=100 * her / max(her.sum(), 1), name=name, marker=dict(color=color, cornerradius=5),
                        text=[f"{v:.0f}%" for v in 100 * her / max(her.sum(), 1)], textposition="outside",
                        customdata=her / max(p["gp"], 1),
                        hovertemplate="%{x}<br>%{y:.0f}% of her points · %{customdata:.1f} per game<extra></extra>"))
    ph.add_trace(go.Bar(x=list(cols), y=100 * lg / lg.sum(), name="League players", marker=dict(color=C_LEAGUE, cornerradius=5),
                        text=[f"{v:.0f}%" for v in 100 * lg / lg.sum()], textposition="outside"))
    ph.update_layout(height=330, barmode="group", margin=dict(l=10, r=10, t=30, b=10),
                     legend=dict(orientation="h", y=1.12, x=0), yaxis=dict(ticksuffix="%", rangemode="tozero"))
    st.plotly_chart(ph, width="stretch", theme=None)

note = ("Minutes and individual stats are computed from the FEB play-by-play (checked against the official box "
        "score: points, rebounds and assists match in 99.9% of player-games, minutes within 1 min in 97%)."
        if COMP == "LF Endesa" else
        "Minutes and individual stats are computed from the FIBA play-by-play and substitutions; they may differ "
        "slightly from the official box score.")
st.caption(note)

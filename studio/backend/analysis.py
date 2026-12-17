"""Analysis API: Casademont Zaragoza home, competitors and team analysis (formerly the Streamlit app).

All numbers come from src/ (team_data, metrics, shots, player_stats, player_bio); charts are built
here as Plotly figures (club template from plot_theme.py) and sent as JSON, drawn with plotly.js.
Images (crests, logos, photos) are served by URL so the JSON stays small.
"""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from flask import Blueprint, Response, abort, jsonify, request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import media  # noqa: E402
import player_bio  # noqa: E402
import team_data as td  # noqa: E402
import plot_theme as ui  # noqa: E402  (club palette + Plotly template "zgz")
from court import HALF, WIDTH, plotly_court_shapes  # noqa: E402
from metrics import context_points, league_profile, lineup_ratings, phase_table, season_table  # noqa: E402
from shots import ZONES, zone_table  # noqa: E402

bp = Blueprint("analysis", __name__)
C_TEAM, C_LEAGUE, C_MISS = ui.RED, ui.LEAGUE, "#BFB0B5"


# ---------------------------------------------------------------- helpers
def fig_json(fig: go.Figure) -> dict:
    fig.update_layout(template=None)          # template applied below without its big defaults
    d = json.loads(fig.to_json())
    d["layout"]["template"] = TEMPLATE
    return d


TEMPLATE = json.loads(go.Figure(layout=dict(template="zgz")).to_json())["layout"]["template"]


def records(df: pd.DataFrame) -> list[dict]:
    return json.loads(df.to_json(orient="records", date_format="iso"))


def comp_arg() -> str:
    c = request.args.get("comp", "LF Endesa")
    if c not in td.COMPETITIONS:
        abort(400, f"unknown competition {c}")
    return c


def team_arg(comp: str) -> str:
    team = request.args.get("team", td.DEFAULT_TEAM)
    tg = td.load(comp)[1]
    if team not in set(tg.loc[tg["in_comp"], "team"] if "in_comp" in tg else tg["team"]):
        abort(404, f"team {team} not in {comp}")
    return team


def title(t: str) -> str:
    return " ".join(str(t).split()).title()


# Images are cached by the browser for an hour; this version changes on every app start, so new
# photos / crests show up after a restart without clearing the browser cache.
IMG_VERSION = str(int(__import__("time").time()))


def crest_url(team: str) -> str:
    from urllib.parse import quote
    return f"/api/analysis/crest?team={quote(team)}&v={IMG_VERSION}"


def photo_url(lic, comp: str) -> str:
    from urllib.parse import quote
    return f"/api/analysis/photo?lic={quote(str(lic))}&comp={quote(comp)}&v={IMG_VERSION}"


def team_games(comp: str, team: str) -> pd.DataFrame:
    tg = td.load(comp)[1]
    g = tg[tg["team"] == team].copy()
    g["_r"] = pd.to_numeric(g["round"], errors="coerce")
    g = g.sort_values("_r")
    g["label"] = [f"R{r} · {'vs' if h else '@'} {title(o)} · {'W' if w else 'L'} {p}-{op}"
                  for r, h, o, w, p, op in zip(g["round"], g["home"], g["opp"], g["win"], g["pts"], g["opp_pts"])]
    return g


def selected_games(comp: str, team: str) -> list[str]:
    """?games=all | last5 | id,id,..."""
    g = team_games(comp, team)
    sel = request.args.get("games", "all")
    if sel == "all":
        return g["game_id"].tolist()
    if sel == "last5":
        return g["game_id"].tail(5).tolist()
    ids = set(sel.split(","))
    return [x for x in g["game_id"] if x in ids]


def _data_uri_response(uri: str) -> Response:
    head, b64 = uri.split(",", 1)
    mime = head[5:].split(";")[0]
    r = Response(base64.b64decode(b64), mimetype=mime)
    r.headers["Cache-Control"] = "public, max-age=3600"
    return r


# ---------------------------------------------------------------- images
@bp.get("/api/analysis/crest")
def crest():
    return _data_uri_response(media.team_crest(request.args.get("team", "")))


@bp.get("/api/analysis/complogo")
def complogo():
    return _data_uri_response(media.competition_logo(request.args.get("comp", "")))


@bp.get("/api/analysis/photo")
def photo():
    comp = comp_arg()
    lic = request.args.get("lic", "")
    players = td.load(comp)[3].drop_duplicates("license").set_index("license")
    if lic in players.index:
        r = players.loc[lic]
        num = r["number"] if isinstance(r["number"], str) else None
        return _data_uri_response(media.player_photo(r["player"], r["team"], lic, num))
    return _data_uri_response(media.player_photo("?", ""))


# ---------------------------------------------------------------- meta
@bp.get("/api/analysis/meta")
def meta():
    comps = []
    for c, (_, _, source) in td.COMPETITIONS.items():
        season = season_table(td.load(c)[1])
        comps.append({"name": c, "source": source, "logo": f"/api/analysis/complogo?comp={c}",
                      "teams": [{"team": t, "name": title(t), "crest": crest_url(t)} for t in sorted(season.index)]})
    return jsonify({"default_team": td.DEFAULT_TEAM, "competitions": comps})


# ---------------------------------------------------------------- quick search (Cmd+K)
@bp.get("/api/analysis/search")
def search_index():
    """Every team and player of both competitions, for the search box (filtered in the browser)."""
    items = []
    for comp in td.COMPETITIONS:
        season = season_table(td.load(comp)[1])
        for t in sorted(season.index):
            items.append({"kind": "team", "comp": comp, "team": t, "label": title(t), "crest": crest_url(t)})
        pt = td.player_table(comp)
        for r in pt.itertuples():
            items.append({"kind": "player", "comp": comp, "team": r.team, "label": media.short_name(r.player),
                          "team_label": title(r.team), "license": r.license, "photo": photo_url(r.license, comp),
                          "number": r.number if isinstance(r.number, str) else None})
    return jsonify({"items": items})


# ---------------------------------------------------------------- team header (banner + KPIs + game list)
@bp.get("/api/analysis/team")
def team_header():
    comp = comp_arg()
    team = team_arg(comp)
    tg = td.load(comp)[1]
    season = season_table(tg)
    n = len(season)
    r = season.loc[team]
    rank = lambda m, asc=False: int(season[m].rank(ascending=asc, method="min")[team])  # noqa: E731
    table, _ = td.standings(comp, team)
    row = table[table["team"].map(td.norm) == td.norm(team)]
    g = team_games(comp, team)
    roll = lambda c, k=1: [None if pd.isna(v) else round(float(v) * k, 3) for v in g[c].rolling(3, 1).mean()]  # noqa: E731
    kpis = [
        dict(label="Net rating", value=f"{r.Net:+.1f}", rank=rank("Net"), spark=roll("net")),
        dict(label="Off. rating", value=f"{r.ORtg:.1f}", rank=rank("ORtg"), spark=roll("ortg")),
        dict(label="Def. rating", value=f"{r.DRtg:.1f}", rank=rank("DRtg", True), spark=roll("drtg")),
        dict(label="Pace", value=f"{r.Pace:.1f}", rank=rank("Pace"), spark=roll("pace40")),
        dict(label="eFG%", value=f"{100 * r['eFG%']:.1f}%", rank=rank("eFG%"), spark=roll("efg", 100)),
        dict(label="TOV%", value=f"{100 * r['TOV%']:.1f}%", rank=rank("TOV%", True), spark=roll("tov_pct", 100)),
    ]
    chips = [("Record", f"{int(r.W)}-{int(r.L)}"),
             ("Position", f"{int(row['pos'].iloc[0])}/{len(table)}" if not row.empty else "–")]
    for other in td.COMPETITIONS:                       # record in the other competition
        if other != comp:
            o = season_table(td.load(other)[1])
            if team in o.index:
                chips.append((other.replace("EuroLeague Women", "EuroLeague"),
                              f"{int(o.loc[team, 'W'])}-{int(o.loc[team, 'L'])}"))
    up = td.next_games(comp, team, n=1)
    if team != td.DEFAULT_TEAM:
        z = td.next_games(comp, td.DEFAULT_TEAM, n=40)
        nz = z[z["opp"] == team]
        if not nz.empty and pd.notna(nz["date"].iloc[0]):
            chips.append(("Next vs Zaragoza", nz["date"].iloc[0].strftime("%d %b")))
    return jsonify({
        "team": team, "name": title(team), "comp": comp, "home": team == td.DEFAULT_TEAM,
        "crest": crest_url(team), "color": media.team_color(team), "comp_logo": f"/api/analysis/complogo?comp={comp}",
        "chips": [{"label": k, "value": v} for k, v in chips],
        "form": [bool(w) for w in g["win"].tail(5)], "n_teams": n, "kpis": kpis,
        "games": [{"game_id": a, "label": b} for a, b in zip(g["game_id"], g["label"])],
    })


# ---------------------------------------------------------------- home: next match + standings
def _when(g) -> str:
    if isinstance(g.get("scheduled"), str) and g["scheduled"]:
        parts = g["scheduled"].split()
        return f"{parts[0].title()[:3]} {' '.join(parts[1:])}"
    return g["date"].strftime("%a %d %b %Y") if pd.notna(g["date"]) else "TBC"


def _phase_label(g) -> str | None:
    code = g.get("phase_code")
    if not isinstance(code, str):
        return None
    name = td.PHASE_NAMES.get(code, g.get("phase"))
    return f"{name} · Group {g['group']}" if isinstance(g.get("group"), str) else name


@bp.get("/api/analysis/home")
def home():
    comp = comp_arg()
    team = td.DEFAULT_TEAM
    season = season_table(td.load(comp)[1])
    phases = td.standings_phases(comp, team)
    phase = request.args.get("phase") or (phases[0]["key"] if phases else None)
    table, ttl = td.standings(comp, team, phase)
    cur = table if not phases or phase == phases[0]["key"] else td.standings(comp, team)[0]  # positions: current stage
    pos = {td.norm(t): p for t, p in zip(cur["team"], cur["pos"])}
    up = td.next_games(comp, team, n=5)
    games = []
    for _, g in up.iterrows():
        opp = g["opp"]
        item = {"game_id": g["game_id"], "opp": opp, "opp_name": title(opp), "opp_crest": crest_url(opp),
                "home_game": bool(g["home_game"]), "round": str(g["round"]), "when": _when(g),
                "phase": _phase_label(g),
                "days": int((g["date"].normalize() - pd.Timestamp.now().normalize()).days) if pd.notna(g["date"]) else None,
                "opp_pos": pos.get(td.norm(opp)),
                "opp_net": None if opp not in season.index else round(float(season.loc[opp, "Net"]), 1)}
        if opp in season.index and not games:
            a, b = season.loc[team], season.loc[opp]
            item["compare"] = [
                ["Net rating", f"{a.Net:+.1f}", f"{b.Net:+.1f}", bool(a.Net >= b.Net)],
                ["Off. rating", f"{a.ORtg:.1f}", f"{b.ORtg:.1f}", bool(a.ORtg >= b.ORtg)],
                ["Def. rating", f"{a.DRtg:.1f}", f"{b.DRtg:.1f}", bool(a.DRtg <= b.DRtg)],
                ["eFG%", f"{100 * a['eFG%']:.1f}", f"{100 * b['eFG%']:.1f}", bool(a["eFG%"] >= b["eFG%"])],
                ["Turnover %", f"{100 * a['TOV%']:.1f}", f"{100 * b['TOV%']:.1f}", bool(a["TOV%"] <= b["TOV%"])],
                ["Position", str(pos.get(td.norm(team), "–")), str(pos.get(td.norm(opp), "–")),
                 bool(pos.get(td.norm(team), 99) <= pos.get(td.norm(opp), 99))]]
        games.append(item)
    rows = table.assign(name=table["team"].map(title), crest=table["team"].map(crest_url),
                        me=table["team"].map(td.norm) == td.norm(team))
    return jsonify({"next": games, "standings_title": ttl, "standings": records(rows),
                    "phases": phases, "phase": phase})


# ---------------------------------------------------------------- tab: profile
@bp.get("/api/analysis/team/profile")
def tab_profile():
    comp = comp_arg()
    team = team_arg(comp)
    season = season_table(td.load(comp)[1])
    prof = league_profile(season, team).iloc[::-1]
    fig = go.Figure(go.Bar(x=[100] * len(prof), y=prof["label"], orientation="h", hoverinfo="skip", showlegend=False,
                           marker=dict(color="#F3ECEA", cornerradius=8)))
    fig.add_trace(go.Bar(
        x=prof["percentile"], y=prof["label"], orientation="h", showlegend=False,
        marker=dict(color=[ui.tier_color(v) for v in prof["percentile"]], cornerradius=8),

        customdata=prof[["value_fmt", "rank", "n", "league_median_fmt"]],
        hovertemplate="<b>%{y}</b><br>Value: %{customdata[0]}<br>Rank: %{customdata[1]} of %{customdata[2]}"
                      "<br>League median: %{customdata[3]}<br>Percentile: %{x:.0f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=[101] * len(prof), y=prof["label"], mode="text", showlegend=False, hoverinfo="skip",
                             text="<b>" + prof["value_fmt"] + "</b>  #" + prof["rank"].astype(str),
                             textposition="middle right", textfont=dict(color=ui.INK, size=12), cliponaxis=False))
    fig.add_vline(x=50, line_dash="dash", line_color=C_LEAGUE, annotation_text="league median",
                  annotation_position="top right", annotation_font_color=C_LEAGUE)
    fig.update_layout(height=540, margin=dict(l=10, r=20, t=30, b=56), barmode="overlay", bargap=0.38,
                      xaxis=dict(range=[0, 124], title=f"Percentile in {comp} (100 = best)", tickvals=[0, 25, 50, 75, 100],
                                 showgrid=False))
    return jsonify({"fig": fig_json(fig),
                    "note": "Season totals, all games. Ratings per 100 possessions; possessions built from play-by-play."})


# ---------------------------------------------------------------- tab: roster
@bp.get("/api/analysis/team/roster")
def tab_roster():
    comp = comp_arg()
    team = team_arg(comp)
    _, _, poss, players, _ = td.load(comp)
    sel = selected_games(comp, team)
    tp = poss[poss["game_id"].isin(sel)]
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
    info = players.drop_duplicates("license").set_index("license")
    pt = td.player_table(comp)
    season = pt[pt["team"] == team].drop_duplicates("license").set_index("license")
    one = lambda v: None if pd.isna(v) else round(float(v), 1)  # noqa: E731
    out = []
    for lic, r in ro.iterrows():
        p = info.loc[lic] if lic in info.index else None
        sp = season.loc[lic] if lic in season.index else None
        bio = player_bio.bio_by_license(lic) or {}
        out.append({"license": lic, "name": media.short_name(p["player"]) if p is not None else lic,
                    "number": p["number"] if p is not None and isinstance(p["number"], str) else None,
                    "photo": photo_url(lic, comp), "bio": player_bio.bio_line(player_bio.bio_by_license(lic)) or "",
                    "poss": int(r.poss), "ortg": None if pd.isna(r.ORtg) else round(r.ORtg, 1),
                    "drtg": None if pd.isna(r.DRtg) else round(r.DRtg, 1),
                    "net": None if (pd.isna(r.Net) or r.poss < 50) else round(r.Net, 1),
                    "pos": bio.get("position") or "", "gp": int(sp["gp"]) if sp is not None else 0,
                    "pts": one(sp["pts_pg"]) if sp is not None else None,
                    "reb": one(sp["reb_pg"]) if sp is not None else None,
                    "ast": one(sp["ast_pg"]) if sp is not None else None,
                    "min": one(sp["min_pg"]) if sp is not None else None})
    return jsonify({"players": out, "color": media.team_color(team),
                    "note": "On-court ratings per 100 possessions in the selected games, sorted by possessions played "
                            "(net rating hidden under 50 possessions). Click a player for her full profile."})


# ---------------------------------------------------------------- tab: game phases
@bp.get("/api/analysis/team/phases")
def tab_phases():
    comp = comp_arg()
    team = team_arg(comp)
    poss = td.load(comp)[2]
    side = "def" if request.args.get("side") == "def" else "off"
    detail = request.args.get("detail") == "1"
    team_poss = poss[poss["game_id"].isin(selected_games(comp, team))]
    pt = phase_table(team_poss, poss, team, side, detail)
    f1 = go.Figure()
    f1.add_trace(go.Bar(name=title(team), x=pt["phase"], y=pt["team_PPP"], marker_color=C_TEAM,
                        text=pt["team_PPP"].map("{:.2f}".format), textposition="outside", customdata=pt[["team_poss"]],
                        hovertemplate="%{x}<br>PPP %{y:.2f}<br>%{customdata[0]} possessions<extra></extra>"))
    f1.add_trace(go.Bar(name="League", x=pt["phase"], y=pt["league_PPP"], marker_color=C_LEAGUE,
                        text=pt["league_PPP"].map("{:.2f}".format), textposition="outside",
                        hovertemplate="%{x}<br>League PPP %{y:.2f}<extra></extra>"))
    f1.update_layout(title="Points per possession" + (" allowed" if side == "def" else ""), barmode="group", height=380,
                     margin=dict(l=10, r=30, t=40, b=64), legend=dict(orientation="h", y=-0.15),
                     yaxis=dict(rangemode="tozero"))
    f2 = go.Figure()
    f2.add_trace(go.Bar(name=title(team), x=pt["phase"], y=100 * pt["team_share"], marker_color=C_TEAM,
                        text=(100 * pt["team_share"]).map("{:.0f}%".format), textposition="outside"))
    f2.add_trace(go.Bar(name="League", x=pt["phase"], y=100 * pt["league_share"], marker_color=C_LEAGUE,
                        text=(100 * pt["league_share"]).map("{:.0f}%".format), textposition="outside"))
    f2.update_layout(title="Share of possessions", barmode="group", height=380, margin=dict(l=10, r=30, t=40, b=64),
                     legend=dict(orientation="h", y=-0.15), yaxis=dict(ticksuffix="%", rangemode="tozero"))
    tbl = pt[["phase", "team_poss", "team_share", "team_PPP", "league_PPP", "PPP_diff", "team_eFG%", "team_TOV%"]]
    cp, mine = context_points(poss), context_points(team_poss)
    labels = {"pts_off_to": "Points off turnovers", "transition_pts": "Transition points",
              "second_chance_pts": "Second-chance points"}
    ctx = []
    for k, lab in labels.items():
        key = k if side == "off" else "opp_" + k
        val = float(mine.loc[team, key])
        ctx.append({"label": lab + (" allowed" if side == "def" else ""), "value": round(val, 1),
                    "rank": int(cp[key].rank(ascending=(side == "def"), method="min")[team]),
                    "vs_median": round(val - float(cp[key].median()), 1), "good_if_positive": side == "off"})
    return jsonify({"ppp": fig_json(f1), "share": fig_json(f2), "table": records(tbl), "context": ctx,
                    "n_teams": int(len(cp)),
                    "note": "Phase inferred from the play-by-play clock (no ball location): time from the start of the "
                            "possession to its first shot, free-throw trip or turnover. Transition ≤ 8 s · Organized "
                            "(early offense 8–14 s, half court > 14 s) · Set pieces = timeout before the first attempt "
                            "(ATO) or first attempt ≤ 8 s after an inbound. League = all games of the competition."})


def shot_heat(fig, d, color: str):
    """Soft heat layer under the shot dots: where the attempts come from (density contour, team colour)."""
    if len(d) < 40:
        return
    r, g, b = (int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    fig.add_trace(go.Histogram2dContour(
        x=d["cx"], y=d["cy"], ncontours=14, showscale=False, hoverinfo="skip", showlegend=False,
        contours=dict(coloring="fill", showlines=False), line=dict(width=0),
        colorscale=[[0, f"rgba({r},{g},{b},0)"], [0.35, f"rgba({r},{g},{b},0.10)"], [1, f"rgba({r},{g},{b},0.5)"]],
        nbinsx=12, nbinsy=10))


# ---------------------------------------------------------------- tab: shooting
@bp.get("/api/analysis/team/shooting")
def tab_shooting():
    comp = comp_arg()
    team = team_arg(comp)
    shots = td.load(comp)[4]
    g = team_games(comp, team).set_index("game_id")["label"]
    s_team = shots[(shots["team_name"] == team) & shots["game_id"].isin(selected_games(comp, team))]
    who = [x for x in request.args.get("players", "").split("|") if x]
    zones = [x for x in request.args.get("zones", "").split("|") if x]
    result = request.args.get("result", "all")
    s = s_team[s_team["player_name"].isin(who)] if who else s_team
    if zones:
        s = s[s["zone"].isin(zones)]
    if result in ("made", "missed"):
        s = s[s["made"] == (1 if result == "made" else 0)]
    court = go.Figure()
    shot_heat(court, s, C_TEAM)
    for made, color, name, symbol in [(0, C_MISS, "Missed", "circle-open"), (1, C_TEAM, "Made", "circle")]:
        d = s[s["made"] == made]
        court.add_trace(go.Scattergl(
            x=d["cx"], y=d["cy"], mode="markers", name=name,
            marker=dict(color=color, size=8, symbol=symbol, line=dict(width=1, color="white" if made else color)),
            customdata=pd.DataFrame({"p": d["player_name"].map(title), "z": d["zone"], "g": d["game_id"].map(g),
                                     "q": d["quarter"], "t": d["time"], "dist": d["dist_m"].round(1)}),
            hovertemplate="<b>%{customdata[0]}</b> · " + name.lower() + "<br>%{customdata[1]} · %{customdata[5]} m"
                          "<br>%{customdata[2]}<br>Q%{customdata[3]} %{customdata[4]}<extra></extra>"))
    court.update_layout(shapes=plotly_court_shapes("#D3C3BE", 1.5), height=560, plot_bgcolor="#FBF7F4",
                        margin=dict(l=0, r=0, t=30, b=0), legend=dict(orientation="h", y=1.04, x=0),
                        xaxis=dict(range=[-0.3, WIDTH + 0.3], visible=False),
                        yaxis=dict(range=[-0.3, HALF + 0.3], visible=False, scaleanchor="x"))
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
    bars.update_layout(barmode="group", height=560, title=dict(text="Points per shot by zone", y=0.98),
                       margin=dict(l=10, r=30, t=80, b=64), legend=dict(orientation="h", y=1.02, x=0, yanchor="bottom"),
                       yaxis=dict(autorange="reversed"), xaxis=dict(title="Points per shot"))
    names = sorted(s_team["player_name"].dropna().unique())
    lic = td.load(comp)[3].query("team == @team").set_index("player")["license"].to_dict()
    fg = float(s["made"].mean()) if len(s) else 0.0
    return jsonify({"court": fig_json(court), "zones_fig": fig_json(bars), "zones": ZONES,
                    "players": [{"name": n, "label": media.short_name(n), "photo": photo_url(lic.get(n, ""), comp)}
                                for n in names],
                    "summary": f"{len(s)} field-goal attempts · FG {fg:.1%} · "
                               f"{s['pts'].sum() / max(len(s), 1):.2f} points per shot"})


# ---------------------------------------------------------------- tab: lineups
@bp.get("/api/analysis/team/lineups")
def tab_lineups():
    comp = comp_arg()
    team = team_arg(comp)
    _, _, poss, players, _ = td.load(comp)
    min_poss = int(request.args.get("min_poss", 30))
    lu = lineup_ratings(poss[poss["game_id"].isin(selected_games(comp, team))], team, players, min_poss).sort_values("Net")
    if lu.empty:
        return jsonify({"empty": True})
    fig = go.Figure(go.Bar(
        x=lu["Net"], y=lu["Lineup"], orientation="h",
        marker=dict(color=[ui.GOOD if v >= 0 else "#DC2626" for v in lu["Net"]], cornerradius=5),
        text=lu["Net"].map("{:+.1f}".format), textposition="outside", cliponaxis=False,
        customdata=lu[["poss", "ORtg", "DRtg"]],
        hovertemplate="<b>%{y}</b><br>Net %{x:+.1f}<br>ORtg %{customdata[1]:.1f} · DRtg %{customdata[2]:.1f}"
                      "<br>%{customdata[0]} possessions<extra></extra>"))
    fig.update_layout(height=max(300, 34 * len(lu) + 80), margin=dict(l=10, r=30, t=10, b=64),
                      xaxis=dict(title="Net rating (per 100 possessions)", zeroline=True, zerolinecolor="#B8A9AE"))
    best = []
    for _, u in lu.sort_values("Net", ascending=False).head(3).iterrows():
        best.append({"lineup": u["Lineup"], "poss": int(u["poss"]), "ortg": round(u["ORtg"], 1),
                     "drtg": round(u["DRtg"], 1), "net": round(u["Net"], 1),
                     "players": [{"license": l, "photo": photo_url(l, comp)} for l in u["ids"].split("-")]})
    tbl = lu.drop(columns="ids").sort_values("poss", ascending=False)
    return jsonify({"empty": False, "fig": fig_json(fig), "best": best, "table": records(tbl.round(1))})


# ---------------------------------------------------------------- tab: game log
@bp.get("/api/analysis/team/gamelog")
def tab_gamelog():
    comp = comp_arg()
    team = team_arg(comp)
    g = team_games(comp, team)
    gl = g[g["game_id"].isin(selected_games(comp, team))]
    fig = go.Figure(go.Bar(x=gl["label"], y=gl["net"], marker_color=[C_TEAM if w else C_MISS for w in gl["win"]],
                           customdata=gl[["ortg", "drtg", "poss"]],
                           hovertemplate="<b>%{x}</b><br>Net %{y:+.1f}<br>ORtg %{customdata[0]:.1f} · DRtg "
                                         "%{customdata[1]:.1f}<br>%{customdata[2]} possessions<extra></extra>"))
    fig.update_layout(height=380, margin=dict(l=10, r=30, t=10, b=64), xaxis=dict(showticklabels=False),
                      yaxis=dict(title="Net rating", zerolinecolor="#B8A9AE"))
    games = [{"game_id": gid, "round": str(r), "home": bool(h), "opp": title(o), "crest": crest_url(o), "win": bool(w),
              "pts": int(p), "opp_pts": int(op), "label": lab, "poss": int(po), "ortg": round(a, 1), "drtg": round(b, 1),
              "net": round(n, 1), "efg": round(100 * e, 1), "tov": round(100 * t, 1), "orb": round(100 * ob, 1),
              "ftr": round(f, 3)}
             for gid, r, h, o, w, p, op, lab, po, a, b, n, e, t, ob, f in zip(
                 gl["game_id"], gl["round"], gl["home"], gl["opp"], gl["win"], gl["pts"], gl["opp_pts"], gl["label"],
                 gl["poss"], gl["ortg"], gl["drtg"], gl["net"], gl["efg"], gl["tov_pct"], gl["orb_pct"], gl["ftr"])]
    return jsonify({"fig": fig_json(fig), "games": games})


# ---------------------------------------------------------------- player page
@bp.get("/api/analysis/player")
def player_page():
    """Full profile of one player (name, bio, stats, shooting, on-off)."""
    import numpy as np
    comp = comp_arg()
    _, tg, poss, players, shots = td.load(comp)
    pt = td.player_table(comp)
    pg = td.load_player_games(comp)
    ref = pt[pt["qualified"]]
    pid = request.args.get("lic", "")
    if pid not in set(pt["license"]):
        z = pt[pt["team"] == td.DEFAULT_TEAM]
        pid = (z if not z.empty else pt)["license"].iloc[0]
    rows = pt[pt["license"] == pid]
    # a player who changed team mid-season has one row per team: the team asked for (the roster she was
    # opened from), else her current team (the one of her latest game)
    want = request.args.get("team", "")
    if want not in set(rows["team"]):
        lg = pg[(pg["license"] == pid) & (pg["min"] > 0)].copy()
        lg["_r"] = pd.to_numeric(lg["game_id"].map(tg.drop_duplicates("game_id").set_index("game_id")["round"]), errors="coerce")
        cur_tid = str(lg.sort_values("_r")["team_id"].iloc[-1]) if not lg.empty else None
        cur = rows[rows["team_id"].astype(str) == cur_tid]
        want = (cur if not cur.empty else rows)["team"].iloc[0]
    p = rows[rows["team"] == want].iloc[0]
    other_teams = [{"team": r.team, "name": title(r.team), "crest": crest_url(r.team), "gp": int(r.gp)}
                   for r in rows.itertuples()] if len(rows) > 1 else []
    team, name, home = p["team"], media.short_name(p["player"]), p["team"] == td.DEFAULT_TEAM
    color = ui.RED if home else media.team_color(team)
    number = p["number"] if isinstance(p["number"], str) else None
    mates = pt[pt["team"] == team]

    def pctl(col, higher=True, min_col=None, min_val=0.0):
        r = ref if min_col is None else ref[ref[min_col] >= min_val]
        v = p[col]
        if pd.isna(v) or r[col].dropna().empty or (min_col and p[min_col] < min_val):
            return None
        vals = r[col].dropna()
        share = (vals < v).mean() + .5 * (vals == v).mean()
        return float(100 * (share if higher else 1 - share))

    def rank(col, higher=True):
        if not p["qualified"] or pd.isna(p[col]):
            return None
        return int((ref[col] > p[col]).sum() + 1) if higher else int((ref[col] < p[col]).sum() + 1)

    f1 = lambda v: "–" if pd.isna(v) else f"{v:.1f}"  # noqa: E731
    pc = lambda v: "–" if pd.isna(v) else f"{100 * v:.1f}%"  # noqa: E731

    b = player_bio.bio_by_license(pid) or {}
    dash = "–"
    age = (f"{b['age']}" + (f" (born {b['birth_year']})" if b.get("birth_year") and not b.get("birth_date") else "")
           if b.get("age") else dash)
    bio = [("Position", b.get("position_name") or dash), ("Height", f"{b['height_cm']} cm" if b.get("height_cm") else dash),
           ("Age", age), ("Nationality", b.get("nationality") or dash)]
    if b.get("weight_kg"):
        bio.insert(2, ("Weight", f"{b['weight_kg']} kg"))

    mine = pg[(pg["license"] == pid) & (pg["min"] > 0)].merge(
        tg[["game_id", "team", "opp", "home", "win", "pts", "opp_pts", "round"]].rename(
            columns={"pts": "team_pts", "home": "at_home"}), on="game_id", how="left")
    mine = mine[mine["team"] == team].copy()
    mine["_r"] = pd.to_numeric(mine["round"], errors="coerce")
    mine = mine.sort_values("_r")
    mine["reb"] = mine["oreb"] + mine["dreb"]
    mine["ts"] = mine["pts"] / (2 * (mine["fga"] + .44 * mine["fta"])).replace(0, np.nan)
    sp = lambda s, k=1: [None if pd.isna(v) else round(float(v) * k, 3) for v in s.rolling(3, 1).mean()]  # noqa: E731
    n_ref = len(ref)
    kpis = [dict(label="Points", value=f1(p["pts_pg"]), rank=rank("pts_pg"), spark=sp(mine["pts"])),
            dict(label="Rebounds", value=f1(p["reb_pg"]), rank=rank("reb_pg"), spark=sp(mine["reb"])),
            dict(label="Assists", value=f1(p["ast_pg"]), rank=rank("ast_pg"), spark=sp(mine["ast"])),
            dict(label="TS%", value=pc(p["ts"]), rank=rank("ts"), spark=sp(mine["ts"], 100)),
            dict(label="Usage", value=pc(p["usg"]), rank=rank("usg"), spark=[]),
            dict(label="Net on", value=f"{p['on_net']:+.1f}", rank=rank("on_net"), spark=sp(mine["plus_minus"]))]

    # radar + stat table
    axes = {"Scoring": [pctl("pts_p40"), pctl("ts")],
            "Shooting": [pctl("fg3_pct", True, "fg3a", 15), pctl("fg3a_p40")],
            "Playmaking": [pctl("ast_p40"), pctl("ast_pct")],
            "Rebounding": [pctl("oreb_p40"), pctl("dreb_p40")],
            "Defense": [pctl("stl_p40"), pctl("blk_p40"), pctl("on_drtg", False)],
            "Ball security": [pctl("tov_pct", False)]}
    vals = [float(np.nanmean([x for x in v if x is not None])) if any(x is not None for x in v) else 0 for v in axes.values()]
    cats = list(axes) + [list(axes)[0]]
    rgba = f"rgba({int(color[1:3], 16)},{int(color[3:5], 16)},{int(color[5:7], 16)},0.22)"
    rad = go.Figure()
    rad.add_trace(go.Scatterpolar(r=[50] * len(cats), theta=cats, mode="lines", name="League median",
                                  line=dict(color=C_LEAGUE, dash="dot", width=1.5), hoverinfo="skip"))
    rad.add_trace(go.Scatterpolar(r=vals + [vals[0]], theta=cats, fill="toself", name=name, fillcolor=rgba,
                                  line=dict(color=color, width=2.5), marker=dict(size=7),
                                  hovertemplate="%{theta}: %{r:.0f}<extra></extra>"))
    rad.update_layout(height=470, margin=dict(l=90, r=90, t=40, b=30), legend=dict(orientation="h", y=-0.05, x=.5, xanchor="center"),
                      polar=dict(bgcolor="rgba(0,0,0,0)",
                                 radialaxis=dict(range=[0, 100], tickvals=[25, 50, 75, 100], gridcolor="#EAE3E0",
                                                 tickfont=dict(size=10, color=ui.MUTED), angle=90),
                                 angularaxis=dict(gridcolor="#EAE3E0", tickfont=dict(size=13, color=ui.INK))))
    groups = [
        ("Scoring", [("Points", f1(p["pts_pg"]), f1(p["pts_p40"]), pctl("pts_p40")),
                     ("2P%", f"{int(p['fgm'] - p['fg3m'])}/{int(p['fga'] - p['fg3a'])}", pc(p["fg2_pct"]), pctl("fg2_pct", True, "fga", 30)),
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
                             ("FT rate", "", pc(p["ft_rate"]), pctl("ft_rate"))])]

    # shooting
    s = shots[(shots["license"] == str(pid)) & (shots["team_name"] == team)]
    court = go.Figure()
    shot_heat(court, s, color)
    for made, col, lab, sym in [(0, C_MISS, "Missed", "circle-open"), (1, color, "Made", "circle")]:
        d = s[s["made"] == made]
        court.add_trace(go.Scattergl(x=d["cx"], y=d["cy"], mode="markers", name=lab,
                                     marker=dict(color=col, size=9, symbol=sym, line=dict(width=1, color="white" if made else col)),
                                     customdata=d[["zone", "dist_m"]].round(1),
                                     hovertemplate="%{customdata[0]} · %{customdata[1]} m<extra>" + lab + "</extra>"))
    court.update_layout(shapes=plotly_court_shapes("#D3C3BE", 1.5), height=520, plot_bgcolor="#FBF7F4",
                        margin=dict(l=0, r=0, t=30, b=0), legend=dict(orientation="h", y=1.05, x=0),
                        xaxis=dict(range=[-0.3, WIDTH + 0.3], visible=False),
                        yaxis=dict(range=[-0.3, HALF + 0.3], visible=False, scaleanchor="x"))
    zt, lt = zone_table(s), zone_table(shots)
    zb = go.Figure()
    zb.add_trace(go.Bar(y=ZONES, x=zt["pps"], orientation="h", name=name, marker=dict(color=color, cornerradius=5),
                        customdata=zt[["share", "fg_pct", "fga"]], text=[f"{v:.2f}" if pd.notna(v) else "" for v in zt["pps"]],
                        textposition="outside",
                        hovertemplate="<b>%{y}</b><br>%{x:.2f} pts/shot · FG %{customdata[1]:.1%}"
                                      "<br>%{customdata[0]:.0%} of her shots (%{customdata[2]} FGA)<extra></extra>"))
    zb.add_trace(go.Bar(y=ZONES, x=lt["pps"], orientation="h", name="League", marker=dict(color=C_LEAGUE, cornerradius=5),
                        hovertemplate="<b>%{y}</b><br>League %{x:.2f} pts/shot<extra></extra>"))
    zb.update_layout(barmode="group", height=300, title="Points per shot by zone", margin=dict(l=10, r=30, t=60, b=30),
                     legend=dict(orientation="h", y=1.14, x=0), yaxis=dict(autorange="reversed"))
    share = 100 * zt["share"].fillna(0)
    mix = go.Figure(go.Bar(x=ZONES, y=share, marker=dict(color=color, cornerradius=5),
                           text=[f"{v:.0f}%" for v in share], textposition="outside",
                           hovertemplate="%{x}: %{y:.0f}% of her shots<extra></extra>"))
    mix.add_trace(go.Scatter(x=ZONES, y=100 * lt["share"], mode="markers", name="League",
                             marker=dict(color=C_LEAGUE, size=11, symbol="line-ew-open", line=dict(width=3)),
                             hovertemplate="League %{y:.0f}%<extra></extra>"))
    mix.update_layout(height=230, title="Shot diet", showlegend=False, margin=dict(l=10, r=10, t=50, b=30),
                      yaxis=dict(ticksuffix="%", rangemode="tozero"))

    # game log
    mine["lbl"] = [f"R{r} {'vs' if h else '@'} {title(o)}" for r, h, o in zip(mine["round"], mine["at_home"], mine["opp"])]
    gl = go.Figure()
    gl.add_trace(go.Bar(x=mine["lbl"], y=mine["pts"], name="Points",
                        marker=dict(color=[color if w else "#D9CDD0" for w in mine["win"]], cornerradius=5),
                        text=mine["pts"].astype(int), textposition="outside",
                        customdata=mine[["min", "reb", "ast", "team_pts", "opp_pts"]],
                        hovertemplate="<b>%{x}</b><br>%{y} pts · %{customdata[1]} reb · %{customdata[2]} ast<br>"
                                      "%{customdata[0]:.0f} min · final %{customdata[3]}-%{customdata[4]}<extra></extra>"))
    gl.add_trace(go.Scatter(x=mine["lbl"], y=mine["plus_minus"], name="+/- on court", yaxis="y2", mode="lines+markers",
                            line=dict(color=ui.MAROON, width=2), marker=dict(size=7), hovertemplate="+/- %{y:+d}<extra></extra>"))
    gl.update_layout(height=360, margin=dict(l=10, r=10, t=30, b=10), legend=dict(orientation="h", y=1.12, x=0),
                     xaxis=dict(showticklabels=False), yaxis=dict(title="Points", rangemode="tozero"),
                     yaxis2=dict(title="+/-", overlaying="y", side="right", showgrid=False, zeroline=True,
                                 tickformat="+.0f", zerolinecolor="#D6CCC8"))
    log = [{"game": lbl, "result": f"{'W' if w else 'L'} {int(a)}-{int(bb)}", "min": int(round(m)), "pts": int(pts),
            "reb": int(rb), "ast": int(asst), "stl": int(st), "blk": int(bk), "tov": int(tv),
            "fg": f"{int(fm)}/{int(fa)}", "fg3": f"{int(tm)}/{int(ta)}", "ft": f"{int(ftm)}/{int(fta)}", "pm": int(pm)}
           for lbl, w, a, bb, m, pts, rb, asst, st, bk, tv, fm, fa, tm, ta, ftm, fta, pm in zip(
               mine["lbl"], mine["win"], mine["team_pts"], mine["opp_pts"], mine["min"], mine["pts"], mine["reb"],
               mine["ast"], mine["stl"], mine["blk"], mine["tov"], mine["fgm"], mine["fga"], mine["fg3m"], mine["fg3a"],
               mine["ftm"], mine["fta"], mine["plus_minus"])][::-1]

    # on / off and partners
    tp = poss[((poss["off_team"] == team) | (poss["def_team"] == team)) & poss["game_id"].isin(mine["game_id"])]
    lu = pd.Series(np.where(tp["off_team"] == team, tp["off_lineup"], tp["def_lineup"]), index=tp.index).astype(str)
    on_mask = lu.str.split("-").apply(lambda x: pid in x)

    def ratings(d):
        o, df_ = d[d["off_team"] == team], d[d["def_team"] == team]
        ortg = 100 * o["pts"].sum() / max(len(o), 1)
        drtg = 100 * df_["pts"].sum() / max(len(df_), 1)
        return {"ORtg": round(ortg, 1), "DRtg": round(drtg, 1), "Net": round(ortg - drtg, 1), "poss": int(len(d))}

    together, lu_on = tp[on_mask], lu[on_mask].str.split("-")
    partners = []
    names = mates.set_index("license")["player"]
    for mate in mates["license"]:
        if mate == pid:
            continue
        d = together[lu_on.apply(lambda x: mate in x)]
        if len(d) >= 60:
            partners.append({"license": mate, "name": media.short_name(names[mate]), "photo": photo_url(mate, comp),
                             "poss": int(len(d)), "net": ratings(d)["Net"]})
    partners = sorted(partners, key=lambda r: -r["net"])[:5]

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

    q_txt = (f"rank among the {n_ref} {comp} players with ≥ 10 min and ≥ 3 games" if p["qualified"]
             else "not ranked: under 10 minutes per game or fewer than 3 games")
    note = ("Minutes and individual stats are computed from the FEB play-by-play (checked against the official box "
            "score: points, rebounds and assists match in 99.9% of player-games, minutes within 1 min in 97%)."
            if comp == "LF Endesa" else
            "Minutes and individual stats are computed from the FIBA play-by-play and substitutions; they may differ "
            "slightly from the official box score.")
    return jsonify({
        "license": pid, "name": name, "full_name": b.get("full_name") or "", "number": number, "team": team,
        "team_name": title(team), "crest": crest_url(team), "home": bool(home), "color": color,
        "comp_logo": f"/api/analysis/complogo?comp={comp}", "photo": photo_url(pid, comp),
        "chips": [{"label": "Games", "value": f"{int(p['gp'])}"}, {"label": "Minutes", "value": f"{p['min_pg']:.1f}"},
                  {"label": "+/- per game", "value": f"{p['pm_pg']:+.1f}"}],
        "bio": [{"label": k, "value": v} for k, v in bio],
        "kpis": kpis, "n_ref": n_ref, "kpi_note": f"Per game · {q_txt} · line = 3-game rolling trend",
        "radar": fig_json(rad), "groups": [{"title": t, "rows": [list(r) for r in rows]} for t, rows in groups],
        "court": fig_json(court), "zones": fig_json(zb), "mix": fig_json(mix),
        "shot_summary": f"{len(s)} attempts · FG {s['made'].mean() if len(s) else 0:.1%} · "
                        f"{s['pts'].sum() / max(len(s), 1):.2f} points per shot",
        "gamelog_fig": fig_json(gl), "gamelog": log,
        "on": ratings(tp[on_mask]), "off": ratings(tp[~on_mask]), "partners": partners, "phases": fig_json(ph),
        "mates": [{"license": l, "name": media.short_name(n)} for l, n in zip(mates["license"], mates["player"])],
        "teams": other_teams,
        "note": note})

"""Assist networks on the team and player pages (official play-by-play, whole season, both competitions)."""
from __future__ import annotations

import pandas as pd
from flask import Blueprint, jsonify, request

from analysis import comp_arg, photo_url, selected_games, team_arg  # noqa: E402  (also puts src/ on the path)
import assists  # noqa: E402
import media  # noqa: E402
import team_data as td  # noqa: E402
from shots import ZONES  # noqa: E402

bp = Blueprint("assists", __name__)


def _people(comp: str):
    names = td.load(comp)[3].drop_duplicates("license").set_index("license")["player"]
    return lambda lic: {"license": lic, "name": media.short_name(names.get(lic, "?")), "photo": photo_url(lic, comp)}


def _made(comp: str) -> pd.DataFrame:
    s = td.load(comp)[4]
    return s[s["made"].astype(bool)]


def _zones(d: pd.DataFrame) -> list[dict]:
    n = d["zone"].value_counts()
    return [{"label": z, "n": int(n[z])} for z in ZONES if z in n]


def _dots(d: pd.DataFrame) -> list[dict]:
    d = d.dropna(subset=["cx", "cy"])
    return [{"x": round(x, 2), "y": round(y, 2), "three": k == "3pt", "passer": a, "scorer": b}
            for x, y, k, a, b in zip(d["cx"], d["cy"], d["kind"], d["passer"], d["scorer"])]


@bp.get("/api/analysis/assists/team")
def team():
    comp = comp_arg()
    name = team_arg(comp)
    who, a, tg = _people(comp), assists.load(comp), td.load(comp)[1]
    tid = str(tg.loc[tg["team"] == name, "team_id"].iloc[0])
    games = selected_games(comp, name)
    d = a[(a["team_id"] == tid) & a["game_id"].isin(games)]
    linked = d.dropna(subset=["scorer"])
    pairs = linked.groupby(["passer", "scorer"]).agg(n=("game_id", "size"), three=("kind", lambda k: int((k == "3pt").sum())),
                                                     two=("kind", lambda k: int((k == "2pt").sum())),
                                                     ft=("kind", lambda k: int((k == "ft").sum()))).reset_index()
    given, got = d["passer"].value_counts(), linked["scorer"].value_counts()
    ids = sorted(set(given.index) | set(got.index), key=lambda i: -(given.get(i, 0) + got.get(i, 0)))
    # share of the made baskets that came from an assist: this team (selected games) and every team (season)
    m = _made(comp)
    in_comp = tg[tg["in_comp"]] if "in_comp" in tg else tg
    fg = a[a["kind"].isin(["2pt", "3pt"])]
    made = m.assign(team_id=m["team_id"].astype(str)).groupby("team_id").size()
    share = (100 * fg.groupby("team_id").size() / made).reindex(in_comp["team_id"].astype(str).unique()).dropna()
    mine = 100 * len(d[d["kind"].isin(["2pt", "3pt"])]) / max(1, int(((m["team_id"].astype(str) == tid) & m["game_id"].isin(games)).sum()))
    top = int(given.head(3).sum())
    return jsonify({
        "players": [{**who(i), "given": int(given.get(i, 0)), "got": int(got.get(i, 0))} for i in ids],
        "pairs": pairs.sort_values(["n", "three"], ascending=False).to_dict("records"),
        "assists": len(d), "games": len(games), "unlinked": int(len(d) - len(linked)),
        "assisted_pct": round(mine, 1), "league_pct": round(float(share.mean()), 1),
        "top3_pct": round(100 * top / max(1, len(d))), "zones": _zones(d), "dots": _dots(d)})


@bp.get("/api/analysis/assists/player")
def player():
    comp, lic = comp_arg(), request.args.get("lic", "")
    who, a, m = _people(comp), assists.load(comp), _made(comp)
    out, got = a[a["passer"] == lic], a[a["scorer"] == lic]
    if out.empty and got.empty:
        return jsonify(None)
    near = lambda d, c: [{**who(i), "n": int(n)} for i, n in d[c].dropna().value_counts().head(6).items()]  # noqa: E731
    fg = int((m["license"] == lic).sum())
    team_n = int((a["team_id"].isin(out["team_id"].unique()) & a["game_id"].isin(out["game_id"].unique())).sum())
    return jsonify({
        "given": len(out), "got": len(got), "to": near(out, "scorer"), "from": near(got, "passer"),
        "to_kinds": {k: int((out["kind"] == k).sum()) for k in ("2pt", "3pt", "ft")},
        "made": fg, "made_assisted": int(got["kind"].isin(["2pt", "3pt"]).sum()),
        "team_share": round(100 * len(out) / team_n) if team_n else None,
        "zones_out": _zones(out), "zones_in": _zones(got), "dots_out": _dots(out), "dots_in": _dots(got)})

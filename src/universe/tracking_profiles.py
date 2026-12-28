"""Tracking numbers for the player and team pages, from all tracked games (built once, read by the app).

Only live play counts: frames where the game clock is running (scorebug anchors) and the court calibration is good.
Positions are resampled to 5 Hz and smoothed before measuring distance: raw 25 fps boxes shake and add metres that
nobody ran. Everything is a reconstruction from broadcast video, never an official statistic.

Player (named positions only)
- movement: live seconds seen, metres per live minute, time in speed zones, fast speed (95th percentile)
- space: median distance to the nearest opponent on offence and on defence
- matchups: on defence, share of the time each opponent was the nearest one
- heatmaps (1 x 1 m, attack to the right), offence and defence
Team
- spacing on offence and on defence (area covered by the five players), nearest-defender distance
Ball screens come from the labels made by hand (manual_labels), not from the tracker.

Usage: python src/universe/tracking_profiles.py          -> data/zaragoza_universe/season=.../processed/profiles.json
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import ConvexHull, QhullError
from scipy.spatial.distance import cdist

sys.path.insert(0, str(Path(__file__).resolve().parent))
from schema import SEASON  # noqa: E402
from tracking_metrics import ZONES, attack_right_tracking  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "zaragoza_universe" / f"season={SEASON}" / "processed"
STEP = 5                 # video frames per sample (25 fps -> 5 Hz)
MAX_SPEED = 8.0          # m/s, faster is a tracking jump
MIN_PLAYER_S = 60        # less live time than this: no movement numbers


def live_mask(t_ms: np.ndarray, anchors: pd.DataFrame) -> np.ndarray:
    """True where the game clock runs: the two scorebug readings around the frame differ by about the video time."""
    a = anchors.sort_values("video_time_ms")
    v, e = a["video_time_ms"].to_numpy() / 1000, a["elapsed_s"].to_numpy()
    i = np.clip(np.searchsorted(v, t_ms / 1000, side="right") - 1, 0, len(v) - 2)
    dv, de = v[i + 1] - v[i], e[i + 1] - e[i]
    return (dv <= 8) & (de > 0) & (de >= 0.5 * dv - 0.5)


def load_game(gid: str) -> pd.DataFrame:
    """5 Hz smoothed positions of the players in live play, attack-normalised."""
    g = PROCESSED / "games" / f"game_id={gid}"
    pt = pd.read_parquet(g / "player_tracking.parquet")
    pt = pt[(pt["id_method"] != "referee") & pt["team_id"].notna() & pt["spatial_valid"].fillna(False)]
    if pt.empty:
        return pt
    pt = pt[["frame_index", "video_time_ms", "track_id", "team_id", "player_id", "x", "y"]].astype(
        {"frame_index": int, "track_id": int, "team_id": int, "x": float, "y": float}).copy()
    pt["k"] = pt["frame_index"] // STEP
    d = pt.groupby(["track_id", "k"], as_index=False).agg(x=("x", "median"), y=("y", "median"), team_id=("team_id", "first"),
                                                         player_id=("player_id", "first"), t=("video_time_ms", "mean"))
    d = d.sort_values(["track_id", "k"])
    for c in ("x", "y"):                                    # about 1 s of smoothing
        r = d.groupby("track_id")[c]
        d[c] = r.transform(lambda s: s.rolling(5, center=True, min_periods=1).median().rolling(5, center=True, min_periods=1).mean())
    gr = d.groupby("track_id")
    dt = gr["k"].diff() * STEP / 25
    v = np.hypot(gr["x"].diff(), gr["y"].diff()) / dt
    d["speed"] = v.where((dt <= 0.41) & (v <= MAX_SPEED))
    d["dt"] = dt.where(d["speed"].notna())
    d = d[live_mask(d["t"].to_numpy(), pd.read_parquet(g / "video_anchors.parquet"))].copy()
    fr = pd.read_parquet(g / "tracking_frames.parquet")[["frame_index", "period"]]
    d["period"] = d["k"].map((fr.assign(k=fr["frame_index"] // STEP).groupby("k")["period"].first()))
    poss = pd.read_parquet(g / "possessions.parquet").dropna(subset=["start_video_ms", "end_video_ms"]).sort_values("start_video_ms")
    att = attack_right_tracking(d.rename(columns={"t": "video_time_ms"}), poss, g)
    right = np.array([att.get((t, int(p)), True) if pd.notna(p) else True for t, p in zip(d["team_id"], d["period"])])
    d["xa"], d["ya"] = np.where(right, d["x"], 28 - d["x"]), np.where(right, d["y"], 15 - d["y"])
    i = np.searchsorted(poss["start_video_ms"].to_numpy(), d["t"].to_numpy(), side="right") - 1
    ok = (i >= 0) & (d["t"].to_numpy() <= poss["end_video_ms"].to_numpy()[np.clip(i, 0, None)])
    d["off"] = np.where(ok, poss["team_id"].to_numpy()[np.clip(i, 0, None)] == d["team_id"].to_numpy(), False)
    d["known"] = ok
    d["game_id"] = gid
    # Set play only (the ball side): all the players of the frame are mostly in one half.
    m = d.groupby("k")["x"].transform("median")
    d["half"] = (m < 11) | (m > 17)
    return d


def nearest(d: pd.DataFrame) -> pd.DataFrame:
    """Nearest opponent of every player in frames with at least 4 players of each team."""
    out = []
    for k, f in d[d["half"]].groupby("k"):
        ts = f["team_id"].unique()
        if len(ts) != 2:
            continue
        a, b = f[f["team_id"] == ts[0]], f[f["team_id"] == ts[1]]
        if len(a) < 4 or len(b) < 4:
            continue
        D = cdist(a[["x", "y"]], b[["x", "y"]])
        for s, o, M in ((a, b, D), (b, a, D.T)):
            j = M.argmin(1)
            out.append(pd.DataFrame({"player_id": s["player_id"].to_numpy(), "team_id": s["team_id"].to_numpy(),
                                     "off": s["off"].to_numpy(), "known": s["known"].to_numpy(), "gap": M.min(1),
                                     "opp": o["player_id"].to_numpy()[j]}))
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["player_id", "team_id", "off", "known", "gap", "opp"])


def spacing(d: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (k, t), f in d[d["half"] & d["known"]].groupby(["k", "team_id"]):
        if len(f) == 5:
            try:
                rows.append((t, bool(f["off"].iloc[0]), ConvexHull(f[["x", "y"]].to_numpy()).volume))
            except QhullError:
                pass
    return pd.DataFrame(rows, columns=["team_id", "off", "area"])


def heat(f: pd.DataFrame) -> list[list[float]] | None:
    if len(f) < 150:                                        # 30 s
        return None
    h = np.histogram2d(f["xa"], f["ya"], bins=[28, 15], range=[[0, 28], [0, 15]])[0]
    return (h / h.sum() * 100).round(2).tolist()


def screens(gids: list[str]) -> pd.DataFrame:
    rows = []
    for gid in gids:
        g = PROCESSED / "games" / f"game_id={gid}"
        m = pd.read_parquet(g / "manual_labels.parquet")
        poss = pd.read_parquet(g / "possessions.parquet").set_index("possession_id")
        for r in m[m["label_type"] == "pnr_coverage"].itertuples():
            j = json.loads(r.players_json)
            p = poss.loc[j["possession_id"]]
            one = lambda k: [x["player_id"] for x in j[k] if x["player_id"]]  # noqa: E731
            rows.append({"game_id": gid, "off_team": int(p["team_id"]), "possession_id": j["possession_id"], "points": int(p["points"]),
                         "type": j["type"], "coverage": r.value, "route": j["route"], "action": j["screener_action"] if isinstance(j["screener_action"], str) else None,
                         "handler": one("handler"), "screener": one("screeners"),
                         "on_ball_def": one("handler_defender"), "big_def": one("screener_defenders"), "ms": r.start_video_ms})
    return pd.DataFrame(rows)


def count(s) -> list[dict]:
    return [{"label": str(k), "n": int(v)} for k, v in Counter(x for x in s if isinstance(x, str) and x).most_common()]


def build() -> dict:
    games = pd.read_parquet(PROCESSED / "catalog" / "games.parquet")
    gids = [g for g in games["game_id"] if (PROCESSED / "games" / f"game_id={g}" / "player_tracking.parquet").exists()]
    D = [d for d in map(load_game, gids) if len(d)]
    if not D:
        return {"players": {}, "teams": {}, "games": []}
    N, S = pd.concat([nearest(d) for d in D]), pd.concat([spacing(d) for d in D])
    d, sc = pd.concat(D, ignore_index=True), screens(gids)
    used = games[games["game_id"].isin(d["game_id"].unique())]
    info = [{"game_id": r.game_id, "label": f"{r.home_team} {r.home_score}-{r.away_score} {r.away_team}".title(), "date": r.date,
             "periods": sorted(int(p) for p in d[d["game_id"] == r.game_id]["period"].dropna().unique())} for r in used.itertuples()]
    players, teams = {}, {}
    named = d[d["player_id"].notna()].astype({"player_id": int})
    for pid, f in named.groupby("player_id"):
        secs = float(f["dt"].sum())
        n = N[N["player_id"] == pid]
        de, of = n[~n["off"].astype(bool) & n["known"].astype(bool)], n[n["off"].astype(bool)]
        mv = f[f["speed"].notna()]
        row = {"team_id": int(f["team_id"].iloc[0]), "live_s": round(secs), "enough": secs >= MIN_PLAYER_S}
        if secs >= MIN_PLAYER_S:
            row.update(m_per_min=round(float((mv["speed"] * mv["dt"]).sum() / secs * 60)), fast_kmh=round(float(mv["speed"].quantile(.95) * 3.6), 1),
                       zones={z: round(100 * float(mv.loc[mv["speed"].between(lo, hi, inclusive="left"), "dt"].sum()) / secs, 1) for z, lo, hi in ZONES})
        row["space_off_m"] = round(float(of["gap"].median()), 1) if len(of) >= 150 else None
        row["gap_def_m"] = round(float(de["gap"].median()), 1) if len(de) >= 150 else None
        who = de[de["opp"].notna()]["opp"].astype(int).value_counts()
        row["matchups"] = [{"player_id": int(o), "share": round(100 * v / who.sum(), 1), "seconds": round(v / 5)} for o, v in who.head(5).items()] \
            if who.sum() >= 150 else []
        row["heat_off"], row["heat_def"] = heat(f[f["off"]]), heat(f[~f["off"] & f["known"]])
        players[str(pid)] = row
    for tid in d["team_id"].unique():
        s, n = S[S["team_id"] == tid], N[N["team_id"] == tid]
        f = d[(d["team_id"] == tid) & d["speed"].notna()]
        teams[str(tid)] = {
            "live_s": round(float(d[d["team_id"] == tid].groupby("game_id")["k"].nunique().sum() / 5)),
            "area_off": round(float(s[s["off"]]["area"].median()), 1) if s["off"].sum() >= 150 else None,
            "area_def": round(float(s[~s["off"]]["area"].median()), 1) if (~s["off"]).sum() >= 150 else None,
            "gap_off": round(float(n[n["off"].astype(bool)]["gap"].median()), 1) if len(n) else None,
            "m_per_min": round(float((f["speed"] * f["dt"]).sum() / f["dt"].sum() * 60)),
            "named_share": round(100 * float(d[d["team_id"] == tid]["player_id"].notna().mean())),
            "heat_off": heat(d[(d["team_id"] == tid) & d["off"]]), "heat_def": heat(d[(d["team_id"] == tid) & ~d["off"] & d["known"]])}
    # Ball screens (labelled by hand)
    if len(sc):
        lab = []
        for gid in sc["game_id"].unique():
            w = pd.read_parquet(PROCESSED / "games" / f"game_id={gid}" / "manual_labels.parquet").query("label_type == 'pnr_watched'")
            po = pd.read_parquet(PROCESSED / "games" / f"game_id={gid}" / "possessions.parquet").set_index("possession_id")
            per = po.loc[[json.loads(j)["possession_id"] for j in w["players_json"]], ["period", "team_id"]]
            lab.append({"game_id": gid, "periods": sorted(int(x) for x in per["period"].unique()), "possessions": len(per)})
            for tid, v in per["team_id"].value_counts().items():
                teams.setdefault(str(int(tid)), {})["poss_watched"] = teams.get(str(int(tid)), {}).get("poss_watched", 0) + int(v)
        for tid in list(teams):
            of, de = sc[sc["off_team"] == int(tid)], sc[sc["off_team"] != int(tid)]
            hc = Counter(h for hs in of["handler"] for h in hs)
            teams[tid]["screens"] = {"off_n": len(of), "off_faced": count(of["coverage"]), "def_n": len(de), "def_used": count(de["coverage"]),
                                     "def_route": count(de["route"]), "off_action": count(of["action"]),
                                     "handlers": [{"player_id": int(k), "n": v} for k, v in hc.most_common(5)]}
        ids = {i for c in ("handler", "screener", "on_ball_def", "big_def") for v in sc[c] for i in v}
        for pid in ids:
            has = lambda c: sc[sc[c].map(lambda v: pid in v)]  # noqa: E731, B023
            h, s, o, b = has("handler"), has("screener"), has("on_ball_def"), has("big_def")
            players.setdefault(str(pid), {"enough": False, "live_s": 0})["screens"] = {
                "handler": len(h), "handler_faced": count(h["coverage"]), "screener": len(s), "screener_action": count(s["action"]),
                "on_ball_def": len(o), "on_ball_route": count(o["route"]), "big_def": len(b), "big_coverage": count(b["coverage"])}
    else:
        lab = []
    return {"games": info, "labelled": lab, "players": players, "teams": teams, "zones": {z: [lo, hi] for z, lo, hi in ZONES}}


if __name__ == "__main__":
    r = build()
    (PROCESSED / "profiles.json").write_text(json.dumps(r))
    print("games", len(r["games"]), "players", len(r["players"]), "teams", len(r["teams"]))

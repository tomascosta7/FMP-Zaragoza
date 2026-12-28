"""Physical and spatial metrics from the player tracking of a game.

Per player (identified) and per unidentified team group:
- tracked time, distance, distance per minute
- peak speed (95th percentile of the smoothed speed, robust to tracking noise)
- time and distance in speed zones (walk < 2, jog 2-4, run 4-5.5, sprint > 5.5 m/s;
  our own thresholds, to be checked against women's basketball literature)
- heatmap (1 x 1 m cells) with the attack always to the right (direction from the own possessions of each team)
Per possession (offensive team):
- spacing: mean distance to the team centroid and convex hull area of the players on court

Everything is a research reconstruction from broadcast video, not an official statistic.

Usage:  python src/universe/tracking_metrics.py FEB_2522854
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from schema import SEASON  # noqa: E402

ROOT = HERE.parents[1]
PROCESSED = ROOT / "data" / "zaragoza_universe" / f"season={SEASON}" / "processed"
ZONES = [("walk", 0, 2.0), ("jog", 2.0, 4.0), ("run", 4.0, 5.5), ("sprint", 5.5, 99)]
MAX_SPEED = 9.0   # m/s; faster steps are tracking jumps


def attack_right(gdir: Path) -> dict[tuple[int, int], bool]:
    """(team_id, period) -> True if the team attacks the basket at x = 28 (from its official shots)."""
    s = pd.read_parquet(gdir / "shots.parquet")
    s = s[s["x"].notna()]
    out = {}
    for (team, per), g in s.groupby(["team_id", "period"]):
        out[(int(team), int(per))] = bool(g["x"].median() > 14)
    # Fill missing periods: teams switch baskets at half time (FIBA): Q1=Q2, Q3=Q4, and Q3 = not Q1.
    for team in s["team_id"].dropna().unique():
        team = int(team)
        for per in range(1, 5):
            if (team, per) not in out:
                twin = {1: 2, 2: 1, 3: 4, 4: 3}[per]
                if (team, twin) in out:
                    out[(team, per)] = out[(team, twin)]
                elif (team, 1 if per > 2 else 3) in out:
                    out[(team, per)] = not out[(team, 1 if per > 2 else 3)]
    return out


def attack_right_tracking(pt: pd.DataFrame, poss: pd.DataFrame, gdir: Path) -> dict[tuple[int, int], bool]:
    """Same, in the coordinates of the tracking: where each team spends its own possessions.

    The FEB shot chart is drawn from the other side of the court (turned 180 degrees from the broadcast camera),
    so the official shots cannot tell the direction for the tracking. They only fill in when nothing is tracked.
    pt needs team_id, period, x and video_time_ms."""
    out = {k: not v for k, v in attack_right(gdir).items()}
    p = poss.dropna(subset=["start_video_ms", "end_video_ms"]).sort_values("start_video_ms")
    t = pt["video_time_ms"].to_numpy(float)
    i = np.searchsorted(p["start_video_ms"].to_numpy(float), t, side="right") - 1
    j = np.clip(i, 0, None)
    own = (i >= 0) & (t <= p["end_video_ms"].to_numpy(float)[j]) & (p["team_id"].to_numpy(int)[j] == pt["team_id"].to_numpy(int))
    g = pt[own & pt["period"].notna().to_numpy()]
    for (team, per), f in g.groupby(["team_id", "period"]):
        if len(f) >= 500:
            out[(int(team), int(per))] = bool(f["x"].median() > 14)
    return out


def step_table(pt: pd.DataFrame) -> pd.DataFrame:
    """Per-observation speed and step distance along each track (smoothed positions)."""
    pt = pt.sort_values(["track_id", "video_time_ms"]).copy()
    g = pt.groupby("track_id")
    for c in ("x", "y"):
        pt[c + "_s"] = g[c].transform(lambda s: s.rolling(5, center=True, min_periods=1).median())
    dt = g["video_time_ms"].diff() / 1000
    step = np.hypot(pt.groupby("track_id")["x_s"].diff(), pt.groupby("track_id")["y_s"].diff())
    pt["dt"] = dt
    pt["step"] = step
    pt["speed"] = (step / dt).where((dt > 0) & (dt <= 0.25))
    pt.loc[pt["speed"] > MAX_SPEED, ["speed", "step"]] = np.nan
    pt["speed_s"] = pt.groupby("track_id")["speed"].transform(lambda s: s.rolling(5, center=True, min_periods=2).median())
    return pt


def player_metrics(pt: pd.DataFrame, key: str) -> list[dict]:
    rows = []
    for k, g in pt.groupby(key):
        valid = g["dt"].between(0, 0.25)
        secs = float(g.loc[valid, "dt"].sum())
        if secs < 1:
            continue
        dist = float(g["step"].where(valid).sum())
        sp = g["speed_s"].dropna()
        zones = {}
        for name, lo, hi in ZONES:
            m = valid & g["speed_s"].between(lo, hi, inclusive="left")
            zones[name] = {"seconds": round(float(g.loc[m, "dt"].sum()), 1), "metres": round(float(g.loc[m, "step"].sum()), 1)}
        rows.append({key: k, "tracked_s": round(secs, 1), "distance_m": round(dist, 1),
                     "m_per_min": round(dist / secs * 60, 1) if secs else None,
                     "peak_speed_kmh": round(float(sp.quantile(0.95)) * 3.6, 1) if len(sp) >= 10 else None,
                     "zones": zones, "team_id": int(g["team_id"].iloc[0]) if g["team_id"].notna().any() else None})
    return rows


def heatmap(g: pd.DataFrame) -> list[list[float]]:
    h, _, _ = np.histogram2d(g["xa"], g["ya"], bins=[28, 15], range=[[0, 28], [0, 15]], weights=g["dt"].fillna(0))
    tot = h.sum()
    return (h / tot).round(4).tolist() if tot else h.tolist()


def spacing(pt: pd.DataFrame, poss: pd.DataFrame) -> list[dict]:
    from scipy.spatial import ConvexHull
    out = []
    for p in poss.itertuples():
        if pd.isna(p.start_video_ms) or pd.isna(p.end_video_ms):
            continue
        g = pt[(pt["video_time_ms"] >= p.start_video_ms) & (pt["video_time_ms"] <= p.end_video_ms)
               & (pt["team_id"] == p.team_id) & pt["spatial_valid"].fillna(False)]
        if g.empty:
            continue
        d, a = [], []
        for _, f in g.groupby("frame_index"):
            if len(f) < 4:
                continue
            xy = f[["x", "y"]].to_numpy()
            d.append(float(np.mean(np.hypot(*(xy - xy.mean(0)).T))))
            try:
                a.append(float(ConvexHull(xy).volume))
            except Exception:
                pass
        if d:
            out.append({"possession_id": p.possession_id, "team_id": int(p.team_id), "period": int(p.period),
                        "start_video_ms": float(p.start_video_ms), "outcome": p.outcome, "points": int(p.points),
                        "frames": len(d), "spread_m": round(float(np.median(d)), 2),
                        "hull_m2": round(float(np.median(a)), 1) if a else None})
    return out


def compute(gid: str) -> dict:
    gdir = PROCESSED / "games" / f"game_id={gid}"
    pt = pd.read_parquet(gdir / "player_tracking.parquet")
    if pt.empty:
        return {"players": [], "unidentified": [], "spacing": [], "coverage": {}}
    fr = pd.read_parquet(gdir / "tracking_frames.parquet")[["frame_index", "period"]]
    pt = pt[(pt["id_method"] != "referee") & pt["team_id"].notna() & pt["spatial_valid"].fillna(False)]
    pt = pt.merge(fr, on="frame_index", how="left")
    st = step_table(pt)
    poss = pd.read_parquet(gdir / "possessions.parquet")
    att = attack_right_tracking(st, poss, gdir)
    right = [att.get((int(t), int(p)), True) if pd.notna(p) else True for t, p in zip(st["team_id"], st["period"])]
    st["xa"] = np.where(right, st["x_s"], 28 - st["x_s"])
    st["ya"] = np.where(right, st["y_s"], 15 - st["y_s"])

    ident = st[st["player_id"].notna()].copy()
    ident["player_id"] = ident["player_id"].astype(int)
    players = player_metrics(ident, "player_id")
    for p in players:
        p["heatmap"] = heatmap(ident[ident["player_id"] == p["player_id"]])
    unid = st[st["player_id"].isna()]
    groups = player_metrics(unid.assign(group=unid["team_id"].astype(int)), "group")
    for gr in groups:
        gr["heatmap"] = heatmap(unid[unid["team_id"] == gr["group"]])
    sp = spacing(pt, poss)
    cov = {"tracked_frames": int(pt["frame_index"].nunique()),
           "tracked_seconds": round(float(st.groupby("frame_index")["dt"].first().clip(upper=0.25).sum()), 1),
           "identified_share": round(float(pt["player_id"].notna().mean()), 3)}
    return {"players": players, "unidentified": groups, "spacing": sp, "coverage": cov,
            "zones_definition": {n: [lo, hi] for n, lo, hi in ZONES}}


if __name__ == "__main__":
    r = compute(sys.argv[1])
    for p in r["players"]:
        p.pop("heatmap")
    for p in r["unidentified"]:
        p.pop("heatmap")
    print(json.dumps(r, indent=1, default=str)[:4000])

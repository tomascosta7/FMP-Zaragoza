"""Global stitching of tracklets into one chain per player (lineup-constrained).

Why: from broadcast video, most track breaks are players leaving the picture when the camera pans and
coming back seconds later, or camera cuts (close-ups, replays). No online tracker can bridge those.
But only 5 players per team are on court, and the official lineups say which ones, so the tracks of a
team are at most ~5 people between substitutions.

Method (per team): a min-cost path cover of the tracks. Track a can be followed by track b when b starts
after a ends and the move is physically possible (distance <= 1.5 m + 7 m/s * gap). Linking a -> b costs
distance + 0.5 * gap - LINK_BONUS; a Hungarian assignment picks the set of links with the lowest total
cost, so a link is made only when it is cheaper than starting a new chain, and every track has at most one
predecessor and one successor. Chains can never overlap in time, so a team never gets more chains alive
at once than players visible at once.

Input: rows with track_id, team, t_ms (time), x, y (metres). Output: list of chains (track ids in order).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

V_MAX = 7.0          # m/s, a player cannot run faster
BASE = 1.5           # m, calibration / box noise
MAX_GAP_S = 20.0     # never link over a longer gap (substitutions, timeouts)
LINK_BONUS = 12.0    # how much cheaper a link must be than opening a new chain


def summarise(rows: pd.DataFrame) -> pd.DataFrame:
    r = rows.dropna(subset=["x", "y"]).sort_values("t_ms")
    g = r.groupby("track_id")
    return pd.DataFrame({"team": g["team"].agg(lambda s: s.mode().iloc[0]), "t0": g["t_ms"].min(), "t1": g["t_ms"].max(),
                         "x0": g["x"].first(), "y0": g["y"].first(), "x1": g["x"].last(), "y1": g["y"].last(),
                         "n": g.size()})


def chains_for_team(tr: pd.DataFrame) -> list[list[int]]:
    ids = list(tr.index)
    n = len(ids)
    if n == 0:
        return []
    big = 1e6
    C = np.full((n, n), big)
    for i, a in enumerate(ids):
        ra = tr.loc[a]
        for j, b in enumerate(ids):
            rb = tr.loc[b]
            gap = (rb.t0 - ra.t1) / 1000
            if gap <= 0 or gap > MAX_GAP_S:
                continue
            dist = float(np.hypot(rb.x0 - ra.x1, rb.y0 - ra.y1))
            if dist > BASE + V_MAX * gap:
                continue
            cost = dist + 0.5 * gap - LINK_BONUS
            if cost < 0:
                C[i, j] = cost
    # Hungarian with an explicit "no link" option: pad with a diagonal of zeros.
    M = np.full((n, 2 * n), big)
    M[:, :n] = C
    M[:, n:] = np.where(np.eye(n, dtype=bool), 0.0, big)
    r, c = linear_sum_assignment(M)
    succ = {ids[i]: ids[j] for i, j in zip(r, c) if j < n and C[i, j] < big}
    pred = {b: a for a, b in succ.items()}
    out = []
    for t in sorted(ids, key=lambda k: tr.loc[k, "t0"]):
        if t in pred:
            continue
        ch = [t]
        while ch[-1] in succ:
            ch.append(succ[ch[-1]])
        out.append([int(x) for x in ch])
    return out


def stitch_global(rows: pd.DataFrame) -> list[list[int]]:
    tr = summarise(rows)
    chains = []
    for team in sorted(tr["team"].dropna().unique(), key=str):
        chains += chains_for_team(tr[tr["team"] == team])
    return chains


if __name__ == "__main__":           # quick test on a tracking run: python stitch_global.py <run>/tracks.csv
    import sys
    t = pd.read_csv(sys.argv[1])
    t = t[t["track_id"] >= 0].assign(t_ms=lambda d: d["video_ms"])
    ch = stitch_global(t)
    tr = summarise(t)
    for team in sorted(tr["team"].unique()):
        mine = [c for c in ch if tr.loc[c[0], "team"] == team]
        print(team, "tracks", int((tr["team"] == team).sum()), "-> chains", len(mine), [len(c) for c in mine])

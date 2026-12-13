"""Shot location helpers: FEB shot-chart coordinates (0-100 % of the full court) to a
half court in metres, distance to the rim and shot zones."""
import numpy as np
import pandas as pd

from court import BASKET, CORNER_LEN

COURT_L, COURT_W = 28.0, 15.0
# FEB's frame puts the rim ~2.1 m from the baseline (official: 1.575 m). Calibrated on all
# 2026-27 shots: the densest point of 2-pt attempts is at 2.1 m, and with the rim there the
# 3rd percentile of above-the-break 3s sits at 6.74 m (the 3-pt line is 6.75 m).
FEB_RIM_OFFSET_M = 2.1 - BASKET[1]
ZONES = ["Restricted area", "Paint (non-RA)", "Mid-range", "Corner 3", "Above-break 3"]


def add_court_coords(shots: pd.DataFrame) -> pd.DataFrame:
    """Adds: is3, cx (width, m), cy (from baseline, m), dist_m, zone, pts."""
    s = shots.copy()
    s["is3"] = s["pbp_text"].fillna("").str.contains("TIRO DE 3")
    far = s["x"] > 50                                   # shots at the other basket -> mirror
    x = np.where(far, 100 - s["x"], s["x"])
    y = np.where(far, 100 - s["y"], s["y"])
    s["cy"] = np.clip(x / 100 * COURT_L - FEB_RIM_OFFSET_M, 0.05, None)  # distance from baseline
    s["cx"] = y / 100 * COURT_W                         # width
    s["dist_m"] = np.hypot(s["cx"] - BASKET[0], s["cy"] - BASKET[1])
    paint = (s["cy"] <= 5.8) & ((s["cx"] - BASKET[0]).abs() <= 2.45)
    s["zone"] = np.select(
        [s["is3"] & (s["cy"] <= CORNER_LEN), s["is3"],
         s["dist_m"] <= 1.25, paint],
        ["Corner 3", "Above-break 3", "Restricted area", "Paint (non-RA)"], "Mid-range")
    s["pts"] = s["made"].fillna(0).astype(int) * np.where(s["is3"], 3, 2)
    return s


def zone_table(s: pd.DataFrame) -> pd.DataFrame:
    """FGA share, FG% and points per shot by zone."""
    t = s.groupby("zone").agg(fga=("made", "size"), fgm=("made", "sum"), pts=("pts", "sum")).reindex(ZONES)
    t["share"] = t["fga"] / t["fga"].sum()
    t["fg_pct"] = t["fgm"] / t["fga"]
    t["pps"] = t["pts"] / t["fga"]
    return t

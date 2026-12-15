"""Validate the Zaragoza Tracking Universe (same idea as validate_nba_universe.py).

Per game: every schema table exists with the exact columns, keys are unique, the official layer
matches the official box score (points, FGA/FGM, 3PA/3PM, FTA/FTM, offensive/defensive rebounds,
turnovers, assists), lineups are 5 v 5 and cover the game, shot coordinates are on the court,
and video anchors are consistent. Writes catalog/validation_summary.json and quality_report.csv.

Usage:  python src/universe/validate_universe.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from schema import SEASON, TABLES  # noqa: E402

ROOT = HERE.parents[1]
FEB = ROOT / "data" / "processed" / "feb"
PROCESSED = ROOT / "data" / "zaragoza_universe" / f"season={SEASON}" / "processed"
KEYS = {"official_events": ["event_id"], "shots": ["event_id"], "rebounds": ["event_id"],
        "turnovers": ["event_id"], "fouls": ["event_id"], "possessions": ["possession_id"],
        "lineups": ["lineup_id"], "tracking_frames": ["frame_index"],
        "player_tracking": ["frame_index", "track_id"], "ball_tracking": ["frame_index"],
        "passes": ["pass_id"], "derived_events": ["derived_event_id"], "quality_intervals": ["interval_id"],
        "video_sources": ["video_id"], "video_anchors": ["anchor_id"], "camera_calibration": ["homography_id"],
        "manual_labels": ["label_id"]}


def check_game(gdir: Path) -> list[dict]:
    gid = gdir.name.split("=", 1)[1]
    res = []

    def add(check, ok, detail=""):
        res.append({"game_id": gid, "check": check, "ok": bool(ok), "detail": str(detail)})

    t = {}
    for name, cols in TABLES.items():
        f = gdir / f"{name}.parquet"
        if not f.exists():
            add(f"table:{name}", False, "missing"); continue
        df = pd.read_parquet(f)
        t[name] = df
        add(f"columns:{name}", list(df.columns) == [c[0] for c in cols], "")
        if len(df):
            dup = df.duplicated(subset=KEYS[name]).sum()
            add(f"unique_keys:{name}", dup == 0, f"{dup} duplicates")

    ev = t.get("official_events")
    if ev is None:
        return res
    src = int(gid.split("_")[1])
    box = pd.read_csv(FEB / f"{src}_boxscore.csv")
    shots = ev[ev["event_type"].isin(["2pt", "3pt"])]
    ft = ev[ev["event_type"] == "freethrow"]
    for team_id, b in box.groupby("team_id"):
        s, f = shots[shots["team_id"] == team_id], ft[ft["team_id"] == team_id]
        pts = 2 * (s["made"] & (s["event_type"] == "2pt")).sum() + 3 * (s["made"] & (s["event_type"] == "3pt")).sum() \
            + f["made"].sum()
        rb = t["rebounds"][t["rebounds"]["team_id"] == team_id]
        pairs = {
            "points": (pts, b["pts"].sum()),
            "fga": (len(s), b["fga"].sum()), "fgm": (int(s["made"].sum()), b["fgm"].sum()),
            "fg3a": (int((s["event_type"] == "3pt").sum()), b["p3a"].sum()),
            "fg3m": (int((s["made"] & (s["event_type"] == "3pt")).sum()), b["p3m"].sum()),
            "fta": (len(f), b["p1a"].sum()), "ftm": (int(f["made"].sum()), b["p1m"].sum()),
            "assists": (int((ev["event_type"].eq("assist") & ev["team_id"].eq(team_id)).sum()), b["assist"].sum()),
            "player_oreb": (int(((rb["rebound_kind"] == "offensive") & rb["player_id"].notna()).sum()), b["ro"].sum()),
            "player_dreb": (int(((rb["rebound_kind"] == "defensive") & rb["player_id"].notna()).sum()), b["rd"].sum()),
            "player_tov": (int((t["turnovers"]["team_id"].eq(team_id) & t["turnovers"]["player_id"].notna()).sum()),
                           b["to"].sum()),
        }
        for k, (got, exp) in pairs.items():
            add(f"box:{team_id}:{k}", int(got) == int(exp), f"events={int(got)} box={int(exp)}")

    linked = ev["assist_player_id"].notna()
    n_ast = int((ev["event_type"] == "assist").sum())
    add("assists_linked_to_scoring_event", int(linked.sum()) == n_ast,
        f"{int(linked.sum())} of {n_ast} (shots: {int(linked[shots.index].sum())}, free throws: {int(linked[ft.index].sum())})")
    add("shots_with_coordinates", shots["x"].notna().all(), f"{int(shots['x'].notna().sum())}/{len(shots)}")
    add("shots_spatial_valid", shots["spatial_valid"].fillna(False).all(),
        f"{int(shots['spatial_valid'].fillna(False).sum())}/{len(shots)}")

    lu = t["lineups"]
    sizes = lu["home_players_json"].map(lambda s: len(json.loads(s))).astype(str) + "v" + \
        lu["away_players_json"].map(lambda s: len(json.loads(s))).astype(str)
    add("lineups_5v5", (sizes == "5v5").all(), sizes.value_counts().to_dict())
    covered = (lu["end_elapsed_s"] - lu["start_elapsed_s"]).sum()
    add("lineups_cover_game", abs(covered - ev["elapsed_s"].max()) < 1, f"{covered:.0f}s of {ev['elapsed_s'].max():.0f}s")

    po = t["possessions"]
    by_team = po.groupby("team_id").size()
    add("possessions_balanced", by_team.max() - by_team.min() <= 4, by_team.to_dict())
    add("possession_points_match_score", int(po["points"].sum()) == int(box["pts"].sum()),
        f"{int(po['points'].sum())} vs {int(box['pts'].sum())}")

    va = t["video_anchors"]
    if len(va):
        add("video_anchors_all_periods", va["period"].nunique() == ev["period"].nunique(),
            f"{va['period'].nunique()} of {ev['period'].nunique()} periods")
        va = va.sort_values("video_time_ms")
        add("video_anchors_monotonic", va["elapsed_s"].is_monotonic_increasing,
            "game time never goes back as the video moves on")
        synced = ev["video_time_ms"].notna().mean()
        add("events_with_video_time", synced > 0.99, f"{synced:.1%}")
    return res


def main() -> None:
    games = sorted((PROCESSED / "games").glob("game_id=*"))
    rows = [r for g in games for r in check_game(g)]
    rep = pd.DataFrame(rows)
    cat = PROCESSED / "catalog"
    rep.to_csv(cat / "quality_report.csv", index=False)
    per_game = rep.groupby("game_id")["ok"].all()
    summary = {"season": SEASON, "games": len(games), "valid_games": int(per_game.sum()),
               "invalid_games": int((~per_game).sum()), "checks": len(rep), "failed_checks": int((~rep["ok"]).sum()),
               "problems": rep[~rep["ok"]].groupby("game_id")[["check", "detail"]]
               .apply(lambda d: d.to_dict("records")).to_dict()}
    (cat / "validation_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()

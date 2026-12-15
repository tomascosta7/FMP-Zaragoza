"""Import a tracking run (track_clip.py output) into the Zaragoza Universe tables of a game.

Writes player_tracking, ball_tracking and tracking_frames for the frames of the run (other
frames already in those tables are kept), marks the matching quality intervals and refreshes
the catalog status.

Usage:
    python src/universe/import_tracking.py FEB_2522854 --run data/zaragoza_universe/_work/FEB_2522854/test30s/run \
        --clip-start-s 720 --label prototype_v2
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from schema import SCHEMA_VERSION, SEASON, TABLES, conform  # noqa: E402

ROOT = HERE.parents[1]
PROCESSED = ROOT / "data" / "zaragoza_universe" / f"season={SEASON}" / "processed"


def clock_at(video_ms: np.ndarray, anchors: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """(period, elapsed_s) for video positions, from the nearest earlier scorebug anchor."""
    a = anchors.sort_values("video_time_ms")
    idx = np.searchsorted(a["video_time_ms"].to_numpy(), video_ms, side="right") - 1
    idx = np.clip(idx, 0, len(a) - 1)
    per = a["period"].to_numpy()[idx]
    # Elapsed at the anchor plus the video time since it (clock assumed running; stops shift < 2 s).
    el = a["elapsed_s"].to_numpy()[idx] + np.clip((video_ms - a["video_time_ms"].to_numpy()[idx]) / 1000, 0, 2)
    return per, el


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("game_id")
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--clip-start-s", type=float, required=True, help="Clip start inside the full game video")
    ap.add_argument("--label", default="prototype", help="Provenance label of the tracker version")
    ap.add_argument("--fps", type=float, default=25.0)
    a = ap.parse_args()

    gdir = PROCESSED / "games" / f"game_id={a.game_id}"
    games = pd.read_parquet(PROCESSED / "catalog" / "games.parquet")
    g = games[games["game_id"] == a.game_id].iloc[0]
    # The prototype labels teams by jersey shade; in this game Zaragoza (home) wears dark, Girona light.
    zgz = 1008630
    opp = int(g["away_team_id"]) if int(g["home_team_id"]) == zgz else int(g["home_team_id"])
    team_of = {"zaragoza": zgz, "opponent": opp,
               # legacy colour-based labels of the first prototype (in this game Zaragoza wore dark)
               "dark": int(g["home_team_id"]), "light": int(g["away_team_id"])}
    t = pd.read_csv(a.run / "tracks.csv")
    offset_ms = a.clip_start_s * 1000
    frame_offset = int(round(a.clip_start_s * a.fps))
    t["video_time_ms"] = t["video_ms"] + offset_ms
    t["frame_index"] = t["frame"] + frame_offset
    # Track ids restart at 1 in every run: make them unique in the game (first frame of the run * 1000 + id).
    run_base = int(t["frame_index"].min()) * 1000
    t.loc[t["track_id"] >= 0, "track_id"] = t.loc[t["track_id"] >= 0, "track_id"] + run_base
    # Image boxes per track (for thumbnails and the Review screen), kept next to the run.
    boxes_dir = ROOT / "data" / "zaragoza_universe" / "_work" / a.game_id / "boxes"
    boxes_dir.mkdir(parents=True, exist_ok=True)
    t[t["track_id"] >= 0][["frame_index", "video_time_ms", "track_id", "team", "x0", "y0", "x1", "y1", "conf"]] \
        .to_parquet(boxes_dir / f"boxes_{run_base // 1000}.parquet", index=False)
    anchors = pd.read_parquet(gdir / "video_anchors.parquet")
    base = {"schema_version": SCHEMA_VERSION, "season": SEASON, "game_id": a.game_id}
    prov = f"zgz_tracker_{a.label}"

    pl = t[t["track_id"] >= 0].copy()
    players = pd.DataFrame({**base, "frame_index": pl["frame_index"], "video_time_ms": pl["video_time_ms"],
                            "player_id": np.nan, "track_id": pl["track_id"],
                            "team_id": pl["team"].map(team_of), "x": pl["x_s"], "y": pl["y_s"],
                            "detection_confidence": pl["conf"],
                            "id_method": np.where(pl["team"] == "referee", "referee", "unidentified"),
                            "interpolated": False,
                            "spatial_valid": pl["x_s"].between(0, 28) & pl["y_s"].between(0, 15) & pl["calib_ok"],
                            "provenance": prov})
    players = players.sort_values(["frame_index", "track_id"])
    pl = pl.sort_values(["track_id", "frame_index"])
    dt = pl.groupby("track_id")["video_time_ms"].diff() / 1000
    speed = np.hypot(pl.groupby("track_id")["x_s"].diff(), pl.groupby("track_id")["y_s"].diff()) / dt
    # Broadcast tracking is noisy: median-smooth per track and drop physically impossible values (> 9 m/s).
    speed = speed.where(speed <= 9).groupby(pl["track_id"]).transform(
        lambda s: s.rolling(5, center=True, min_periods=2).median())
    players["speed_ms"] = players.index.map(speed)

    ball = t[t["track_id"] < 0]
    balls = pd.DataFrame({**base, "frame_index": ball["frame_index"], "video_time_ms": ball["video_time_ms"],
                          "x": np.nan, "y": np.nan, "detection_confidence": ball["conf"], "interpolated": False,
                          "spatial_valid": False, "provenance": prov + " (image only, no court position yet)"})

    fr = t.groupby("frame_index").agg(video_time_ms=("video_time_ms", "first"), calib_ok=("calib_ok", "first"),
                                     observed=("track_id", lambda s: int((s >= 0).sum()))).reset_index()
    obs_players = players[players["id_method"] != "referee"].groupby("frame_index").size()
    per, el = clock_at(fr["video_time_ms"].to_numpy(), anchors)
    frames = pd.DataFrame({**base, "frame_index": fr["frame_index"], "video_time_ms": fr["video_time_ms"],
                           "period": per, "elapsed_s": el, "clock_s": per * 600 - el,
                           "camera_view": np.where(fr["calib_ok"], "main", "unknown"),
                           "homography_id": None,
                           "observed_players": fr["frame_index"].map(obs_players).fillna(0),
                           "all_ten_and_ball_observed": False, "lineup_known": True})

    def merge(name: str, new: pd.DataFrame, key: list[str]) -> int:
        f = gdir / f"{name}.parquet"
        old = pd.read_parquet(f) if f.exists() else pd.DataFrame()
        lo, hi = new["video_time_ms"].min(), new["video_time_ms"].max()
        if len(old):
            old = old[(old["video_time_ms"] < lo) | (old["video_time_ms"] > hi)]   # replace this window
        df = conform(pd.concat([old, new]) if len(old) else new, TABLES[name])
        df.to_parquet(gdir / f"{name}.parquet", index=False)
        return len(df)

    counts = {"player_tracking": merge("player_tracking", players, ["frame_index", "track_id"]),
              "ball_tracking": merge("ball_tracking", balls, ["frame_index"]),
              "tracking_frames": merge("tracking_frames", frames, ["frame_index"])}
    # Quality interval for the tracked window.
    q = pd.read_parquet(gdir / "quality_intervals.parquet")
    lo, hi = frames["video_time_ms"].min(), frames["video_time_ms"].max()
    q = q[~q["interval_id"].str.contains("_T", na=False) | (q["start_video_ms"] != lo)]
    q = pd.concat([q, pd.DataFrame([{**base, "interval_id": f"{a.game_id}_T{int(lo)}",
                                     "period": int(frames["period"].iloc[0]),
                                     "start_elapsed_s": float(frames["elapsed_s"].min()),
                                     "end_elapsed_s": float(frames["elapsed_s"].max()),
                                     "start_video_ms": lo, "end_video_ms": hi, "has_tracking": True,
                                     "reason": f"ok ({prov})"}])])
    conform(q, TABLES["quality_intervals"]).to_parquet(gdir / "quality_intervals.parquet", index=False)
    # Catalog
    games.loc[games["game_id"] == a.game_id, "tracking_frames"] = counts["tracking_frames"]
    games.loc[games["game_id"] == a.game_id, "status"] = "tracked_partial"
    games.to_parquet(PROCESSED / "catalog" / "games.parquet", index=False)
    s = json.loads((gdir / "summary.json").read_text())
    s["row_counts"].update(counts)
    s["game"]["status"] = "tracked_partial"
    (gdir / "summary.json").write_text(json.dumps(s, indent=2, default=str), encoding="utf-8")
    print(json.dumps(counts))


if __name__ == "__main__":
    main()

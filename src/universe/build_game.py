"""Build one game of the Zaragoza Tracking Universe from the processed FEB data.

Reads   data/processed/feb/<id>_pbp.csv, _shots.csv, _boxscore.csv, possessions.csv, games.csv
Writes  data/zaragoza_universe/season=2026-27/processed/games/game_id=FEB_<id>/*.parquet + summary.json
        and refreshes the season catalog, manifest.json and data_dictionary.csv.

The source CSVs are never modified. Tracking tables are written empty (with their schema) until
the tracker fills them, so loaders and the validator work from day one.

Usage:
    python src/universe/build_game.py 2522854 --video "/path/to/video.mp4"
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from schema import CATALOG, COURT_L, COURT_W, SCHEMA_VERSION, SEASON, TABLES, conform  # noqa: E402
from shots import FEB_RIM_OFFSET_M, add_court_coords  # noqa: E402

FEB = ROOT / "data" / "processed" / "feb"
UNIVERSE = ROOT / "data" / "zaragoza_universe"
PROCESSED = UNIVERSE / f"season={SEASON}" / "processed"

EVENT_MAP = {
    "shoot": None,  # 2pt / 3pt from the text
    "fthrow": "freethrow", "rebound": "rebound", "foul": "foul", "lose": "turnover",
    "recovery": "steal", "assist": "assist", "blockshot": "block", "subst": "substitution",
    "period": "period", "timeout": "timeout",
}


def is_(v, val: bool) -> bool:
    """NA-safe check that a boolean cell equals val."""
    return v is not pd.NA and v is not None and not (isinstance(v, float) and np.isnan(v)) and bool(v) == val


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def subtype_of(text: str) -> str:
    t = re.sub(r"^\([^)]*\)\s*[^:]*:\s*", "", str(text))
    return re.sub(r"\s*\(.*$", "", t).strip()


def feb_to_court(x_pct: pd.Series, y_pct: pd.Series) -> tuple[pd.Series, pd.Series]:
    """FEB shot-chart % of the full court -> canonical metres (x along length, y across width).
    FEB places the rim ~2.1 m from the baseline (official 1.575 m): shift towards each baseline."""
    x = x_pct / 100 * COURT_L
    x = np.where(x_pct <= 50, x - FEB_RIM_OFFSET_M, x + FEB_RIM_OFFSET_M)
    x = np.clip(x, 0.05, COURT_L - 0.05)
    y = y_pct / 100 * COURT_W
    return pd.Series(x, index=x_pct.index), y


def load_inputs(src_id: int) -> dict:
    pbp = pd.read_csv(FEB / f"{src_id}_pbp.csv")
    pbp = pbp[pbp["deleted"].isna() | (pbp["deleted"] == 0)].copy() if "deleted" in pbp else pbp
    shots = pd.read_csv(FEB / f"{src_id}_shots.csv")
    box = pd.read_csv(FEB / f"{src_id}_boxscore.csv")
    poss = pd.read_csv(FEB / "possessions.csv")
    poss = poss[poss["game_id"] == src_id].copy()
    games = pd.read_csv(FEB / "games.csv")
    meta = games[games["game_id"] == src_id].iloc[0].to_dict()
    return {"pbp": pbp, "shots": shots, "box": box, "poss": poss, "meta": meta}


def official_events(gid: str, d: dict) -> pd.DataFrame:
    p = d["pbp"].sort_values("num").reset_index(drop=True)
    meta = d["meta"]
    names = {int(meta["home_id"]): meta["home"], int(meta["away_id"]): meta["away"]}
    e = pd.DataFrame({
        "schema_version": SCHEMA_VERSION, "season": SEASON, "game_id": gid,
        "event_id": [f"{gid}_{int(n):04d}" for n in p["num"]],
        "play_number": p["num"], "period": p["quarter"], "game_clock": p["time"],
        "clock_s": p["clock_s"], "elapsed_s": p["elapsed_s"],
        "log_time_utc": p["LogTimeUtc"],
        "timestamp_ms": (pd.to_datetime(p["LogTimeUtc"], utc=True).astype("int64") // 1_000_000),
        "description": p["text"], "team_id": p["idTeam"], "player_id": p["idPlayer"],
        "score_home": p["scoreA"], "score_away": p["scoreB"],
        "provenance": "feb_livescore_pbp", "confidence": "official",
    })
    e["team"] = e["team_id"].map(lambda t: names.get(int(t)) if pd.notna(t) else None)
    sub = p["text"].map(subtype_of)
    e["subtype"] = sub
    is3 = p["text"].str.contains("TIRO DE 3", na=False)
    e["event_type"] = np.where(p["action"] == "shoot", np.where(is3, "3pt", "2pt"),
                               p["action"].map(EVENT_MAP).fillna(p["action"]))
    made = pd.Series(pd.NA, index=p.index, dtype="boolean")
    shot_like = p["action"].isin(["shoot", "fthrow"])
    made[shot_like] = p.loc[shot_like, "text"].str.contains("ANOTADO", na=False)
    e["made"] = made

    # Link assists, blocks and steals to the shot / turnover they belong to (same clock).
    e["assist_player_id"] = np.nan
    e["block_player_id"] = np.nan
    e["steal_player_id"] = np.nan
    act = p["action"].tolist()
    for i, a in enumerate(act):
        if a not in ("assist", "blockshot", "recovery"):
            continue
        same_clock = sorted([j for j in range(max(0, i - 12), min(len(p), i + 13))
                             if j != i and p.at[j, "elapsed_s"] == p.at[i, "elapsed_s"]], key=lambda j: abs(j - i))
        if a == "assist":
            # FIBA credits assists on made shots and on fouls that lead to made free throws.
            for kind in ("shoot", "fthrow"):
                hit = [j for j in same_clock if act[j] == kind and is_(e.at[j, "made"], True)
                       and p.at[j, "idTeam"] == p.at[i, "idTeam"] and pd.isna(e.at[j, "assist_player_id"])]
                if hit:
                    e.at[hit[0], "assist_player_id"] = p.at[i, "idPlayer"]; break
            continue
        for j in same_clock:
            if a == "blockshot" and act[j] == "shoot" and is_(e.at[j, "made"], False) \
                    and p.at[j, "idTeam"] != p.at[i, "idTeam"]:
                e.at[j, "block_player_id"] = p.at[i, "idPlayer"]; break
            if a == "recovery" and act[j] == "lose" and p.at[j, "idTeam"] != p.at[i, "idTeam"]:
                e.at[j, "steal_player_id"] = p.at[i, "idPlayer"]; break

    # Shot coordinates from the shot chart (linked by play number).
    s = d["shots"].dropna(subset=["pbp_num"])
    cx, cy = feb_to_court(s["x"], s["y"])
    xy = pd.DataFrame({"play_number": s["pbp_num"].astype(int), "x": cx.values, "y": np.asarray(cy)})
    e = e.merge(xy, on="play_number", how="left")
    e["coordinate_source"] = np.where(e["x"].notna(), "feb_shotchart", "none")
    e["spatial_valid"] = e["x"].between(0, COURT_L) & e["y"].between(0, COURT_W)
    return conform(e, TABLES["official_events"])


def shots_table(ev: pd.DataFrame, d: dict) -> pd.DataFrame:
    s = ev[ev["event_type"].isin(["2pt", "3pt"])].copy()
    s["shot_value"] = np.where(s["event_type"] == "3pt", 3, 2)
    half = add_court_coords(d["shots"].dropna(subset=["pbp_num"]))
    half = half.assign(play_number=half["pbp_num"].astype(int))[["play_number", "dist_m", "zone"]]
    s = s.merge(half, on="play_number", how="left")
    return conform(s, TABLES["shots"])


def rebounds_table(ev: pd.DataFrame) -> pd.DataFrame:
    kinds, last_miss_team, last_period = [], None, None
    for _, r in ev.iterrows():
        if r["period"] != last_period:
            last_miss_team, last_period = None, r["period"]
        if r["event_type"] in ("2pt", "3pt", "freethrow") and is_(r["made"], False):
            last_miss_team = r["team_id"]
        if r["event_type"] == "rebound":
            if last_miss_team is None or pd.isna(r["team_id"]):
                kinds.append("unknown")
            else:
                kinds.append("offensive" if r["team_id"] == last_miss_team else "defensive")
            last_miss_team = None
    rb = ev[ev["event_type"] == "rebound"].copy()
    rb["rebound_kind"] = kinds
    return conform(rb, TABLES["rebounds"])


def lineups_table(gid: str, d: dict, ev: pd.DataFrame) -> pd.DataFrame:
    meta = d["meta"]
    home, away = int(meta["home_id"]), int(meta["away_id"])
    p = d["pbp"].sort_values("num")
    on = {home: set(), away: set()}
    changes = []  # (elapsed_s, period, home_set, away_set)
    for _, r in p.iterrows():
        if r["action"] == "subst" and pd.notna(r["idPlayer"]) and pd.notna(r["idTeam"]):
            team, pid = int(r["idTeam"]), int(r["idPlayer"])
            if "Entra" in str(r["text"]):
                on[team].add(pid)
            elif "Sale" in str(r["text"]):
                on[team].discard(pid)
            snap = (float(r["elapsed_s"]), int(r["quarter"]), sorted(on[home]), sorted(on[away]))
            if changes and changes[-1][0] == snap[0]:
                changes[-1] = snap
            else:
                changes.append(snap)
    end_game = float(ev["elapsed_s"].max())
    rows = []
    for k, (t, per, h, a) in enumerate(changes):
        t_end = changes[k + 1][0] if k + 1 < len(changes) else end_game
        if t_end <= t:
            continue
        rows.append({"schema_version": SCHEMA_VERSION, "season": SEASON, "game_id": gid,
                     "lineup_id": f"{gid}_L{len(rows) + 1:03d}", "period": per,
                     "start_elapsed_s": t, "end_elapsed_s": t_end,
                     "home_players_json": json.dumps(h), "away_players_json": json.dumps(a),
                     "provenance": "feb_substitutions"})
    return conform(pd.DataFrame(rows), TABLES["lineups"])


def possessions_table(gid: str, d: dict) -> pd.DataFrame:
    p = d["poss"].copy()
    out = pd.DataFrame({
        "schema_version": SCHEMA_VERSION, "season": SEASON, "game_id": gid,
        "possession_id": [f"{gid}_P{int(n):03d}" for n in p["poss_num"]],
        "period": p["quarter"], "team_id": p["off_team_id"], "team": p["off_team"],
        "start_elapsed_s": p["start_s"], "end_elapsed_s": p["end_s"],
        "start_type": p["start_type"], "outcome": p["end_type"], "points": p["pts"],
        "off_lineup": p["off_lineup"].astype(str), "def_lineup": p["def_lineup"].astype(str),
        "first_att_s": p["first_att_s"], "after_timeout": p["after_timeout"].astype("boolean"),
        "tracking_available": False,
        "provenance": "src/possessions.py (NBAstuffer definition) on FEB pbp", "confidence": "derived",
    })
    return conform(out, TABLES["possessions"])


def probe_video(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True)
    j = json.loads(out.stdout)
    st, num_den = j["streams"][0], j["streams"][0]["r_frame_rate"].split("/")
    return {"duration_s": float(j["format"]["duration"]), "fps": float(num_den[0]) / float(num_den[1]),
            "width": int(st["width"]), "height": int(st["height"])}


def write(df: pd.DataFrame, path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return len(df)


def build(src_id: int, video: Path | None, record_path: str | None = None) -> dict:
    gid = f"FEB_{src_id}"
    d = load_inputs(src_id)
    gdir = PROCESSED / "games" / f"game_id={gid}"
    ev = official_events(gid, d)
    tables = {
        "official_events": ev,
        "shots": shots_table(ev, d),
        "rebounds": rebounds_table(ev),
        "turnovers": conform(ev[ev["event_type"] == "turnover"], TABLES["turnovers"]),
        "fouls": conform(ev[ev["event_type"] == "foul"], TABLES["fouls"]),
        "possessions": possessions_table(gid, d),
        "lineups": lineups_table(gid, d, ev),
    }
    # Tracking layer and ground truth: empty, schema only (filled later).
    # Kept as they are when they already exist (tracking and labels are never rebuilt from FEB).
    for name in ["tracking_frames", "player_tracking", "ball_tracking", "passes", "derived_events",
                 "camera_calibration", "manual_labels"]:
        f = gdir / f"{name}.parquet"
        tables[name] = pd.read_parquet(f) if f.exists() else conform(pd.DataFrame(), TABLES[name])
    # Quality: one interval per period, not tracked yet.
    q = []
    for per, g in ev.groupby("period"):
        q.append({"schema_version": SCHEMA_VERSION, "season": SEASON, "game_id": gid,
                  "interval_id": f"{gid}_Q{int(per)}", "period": per,
                  "start_elapsed_s": g["elapsed_s"].min(), "end_elapsed_s": g["elapsed_s"].max(),
                  "has_tracking": False, "reason": "not_yet_tracked"})
    qi = pd.DataFrame(q)
    if (gdir / "quality_intervals.parquet").exists():
        old_q = pd.read_parquet(gdir / "quality_intervals.parquet")
        qi = pd.concat([qi, old_q[old_q["has_tracking"].fillna(False)]])
    tables["quality_intervals"] = conform(qi, TABLES["quality_intervals"])
    # Video source (the file is referenced, never copied). Keep existing anchors if any.
    vs = pd.DataFrame()
    if video is not None:
        info = probe_video(video)
        vs = pd.DataFrame([{"schema_version": SCHEMA_VERSION, "season": SEASON, "game_id": gid,
                            "video_id": f"{gid}_SIROKO", "source": "Siroko TV (LF Endesa broadcast)",
                            "local_path": record_path or str(video), **info,
                            "rights_note": "Broadcast video for academic analysis only; not redistributed."}])
    elif (gdir / "video_sources.parquet").exists():
        vs = pd.read_parquet(gdir / "video_sources.parquet")
    tables["video_sources"] = conform(vs, TABLES["video_sources"])
    anchors_path = gdir / "video_anchors.parquet"
    tables["video_anchors"] = (pd.read_parquet(anchors_path) if anchors_path.exists()
                               else conform(pd.DataFrame(), TABLES["video_anchors"]))

    counts = {name: write(df, gdir / f"{name}.parquet") for name, df in tables.items()}
    if counts["video_anchors"]:                       # re-apply the video sync after a rebuild
        from video_sync import apply_sync
        apply_sync(gdir)
    meta = d["meta"]
    synced = tables["video_anchors"]["period"].nunique() >= ev["period"].nunique() if counts["video_anchors"] else False
    game_row = {
        "season": SEASON, "game_id": gid, "source_game_id": src_id, "competition": meta["competition"],
        "round": str(meta["round"]).strip(), "date": str(meta["start_time"]).split(" - ")[0],
        "venue": meta["venue"], "home_team_id": meta["home_id"], "home_team": meta["home"],
        "away_team_id": meta["away_id"], "away_team": meta["away"],
        "home_score": meta["home_pts"], "away_score": meta["away_pts"],
        "official_events": counts["official_events"], "possessions": counts["possessions"],
        "has_video": counts["video_sources"] > 0, "video_synced": bool(synced),
        "tracking_frames": counts["tracking_frames"],
        "status": "tracked_partial" if counts["tracking_frames"] else ("synced" if synced else "official_only"),
        "built_at_utc": now_utc(),
    }
    summary = {"game": game_row, "row_counts": counts,
               "sources": {"pbp": f"data/processed/feb/{src_id}_pbp.csv",
                           "shots": f"data/processed/feb/{src_id}_shots.csv",
                           "boxscore": f"data/processed/feb/{src_id}_boxscore.csv",
                           "possessions": "data/processed/feb/possessions.csv",
                           "origin": "FEB Livescore (baloncestoenvivo.feb.es)"}}
    (gdir / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    update_catalog(game_row, d, gid)
    write_manifest_and_dictionary()
    return summary


def _upsert(path: Path, new: pd.DataFrame, keys: list[str], cols) -> None:
    if path.exists():
        old = pd.read_parquet(path)
        merged = pd.concat([old, new]).drop_duplicates(subset=keys, keep="last")
    else:
        merged = new
    write(conform(merged, cols), path)


def update_catalog(game_row: dict, d: dict, gid: str) -> None:
    cat = PROCESSED / "catalog"
    meta, box = d["meta"], d["box"]
    _upsert(cat / "games.parquet", pd.DataFrame([game_row]), ["game_id"], CATALOG["games"])
    teams = pd.DataFrame([{"season": SEASON, "team_id": meta["home_id"], "name": meta["home"], "source": "feb"},
                          {"season": SEASON, "team_id": meta["away_id"], "name": meta["away"], "source": "feb"}])
    _upsert(cat / "teams.parquet", teams, ["team_id"], CATALOG["teams"])
    pl = pd.DataFrame({"season": SEASON, "player_id": box["id"], "player_name": box["name"],
                       "team_id": box["team_id"], "jersey": box["no"].astype(str),
                       "photo_url": box.get("logo"), "source": "feb"})
    _upsert(cat / "players.parquet", pl, ["player_id"], CATALOG["players"])
    ro = pd.DataFrame({"season": SEASON, "game_id": gid, "player_id": box["id"], "team_id": box["team_id"],
                       "jersey": box["no"].astype(str), "starter": box.get("inn", 0) == 1,
                       "minutes": box["min"] / 60})
    _upsert(cat / "rosters.parquet", ro, ["game_id", "player_id"], CATALOG["rosters"])


def write_manifest_and_dictionary() -> None:
    rows = [{"table": t, "column": c[0], "dtype": c[1], "description": c[2], "unit": c[3], "key_role": c[4],
             "layer": "catalog"} for t, cols in CATALOG.items() for c in cols]
    rows += [{"table": t, "column": c[0], "dtype": c[1], "description": c[2], "unit": c[3], "key_role": c[4],
              "layer": "per_game"} for t, cols in TABLES.items() for c in cols]
    UNIVERSE.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(UNIVERSE / "data_dictionary.csv", index=False)
    games = pd.read_parquet(PROCESSED / "catalog" / "games.parquet")
    totals = {}
    for gdir in sorted((PROCESSED / "games").glob("game_id=*")):
        for t in TABLES:
            f = gdir / f"{t}.parquet"
            if f.exists():
                totals[t] = totals.get(t, 0) + len(pd.read_parquet(f, columns=["game_id"]))
    manifest = {
        "release": f"zaragoza-universe-{SEASON}-{datetime.now():%Y%m%d}",
        "schema_version": SCHEMA_VERSION, "season": SEASON, "prepared_on": f"{datetime.now():%Y-%m-%d}",
        "reference": "NBA Tracking Universe student package (nba-tracking-universe-v1)",
        "units": "metres; FIBA court 28 x 15 m; x along the length, y across the width",
        "games": len(games), "status_counts": games["status"].value_counts().to_dict(),
        "catalog_tables": list(CATALOG), "per_game_tables": list(TABLES), "table_rows": totals,
        "notes": ["Source CSVs in data/processed/feb are never modified.",
                  "Videos are referenced in video_sources, never copied into the universe.",
                  "Derived values (possessions, rebound kinds, tracking actions) are not official facts."],
    }
    (UNIVERSE / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("game_ids", nargs="+", type=int, help="FEB game ids")
    ap.add_argument("--video", type=Path, help="Broadcast video of the game (only with one game id)")
    ap.add_argument("--video-record-path", help="Path to store in video_sources if different from --video")
    a = ap.parse_args()
    for g in a.game_ids:
        s = build(g, a.video if len(a.game_ids) == 1 else None, a.video_record_path)
        print(json.dumps(s["row_counts"]), s["game"]["status"])


if __name__ == "__main__":
    main()

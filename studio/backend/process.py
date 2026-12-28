"""Processing API: run the tracker on a range of the game video as a background job.

Steps (all in src/universe): detect (YOLO on every frame, 25 fps) -> calibrate (from the manual
seeds, floor matching, line refinement, re-localisation) -> track -> import into the universe.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from flask import Blueprint, abort, jsonify, request

from common import map_path, start_job

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "universe"
SEASON = "2026-27"
PROCESSED = ROOT / "data" / "zaragoza_universe" / f"season={SEASON}" / "processed"
WORK = ROOT / "data" / "zaragoza_universe" / "_work"
bp = Blueprint("process", __name__)


def best_model() -> Path:
    ours = sorted((ROOT / "models").glob("zgz_detector_v*.onnx"))
    if ours:
        return ours[-1]
    generic = ROOT / "models" / "yolo11s_1280x736.onnx"
    if not generic.exists():
        abort(500, "no detector model in models/")
    return generic


@bp.get("/api/process/model")
def model():
    m = best_model()
    return jsonify({"model": m.name, "trained": m.name.startswith("zgz_detector")})


@bp.post("/api/games/<gid>/process")
def process(gid: str):
    body = request.get_json(force=True)
    start_ms, end_ms = float(body["start_ms"]), float(body["end_ms"])
    gdir = PROCESSED / "games" / f"game_id={gid}"
    vs = pd.read_parquet(gdir / "video_sources.parquet")
    video = map_path(vs["local_path"].iloc[0])
    if not video.exists():
        abort(400, f"Game video not found: {video.name}. Put the file, with this exact name, in Documents/zaragoza matches.")
    fps = float(vs["fps"].iloc[0])
    cal_f = gdir / "camera_calibration.parquet"
    cal = pd.read_parquet(cal_f) if cal_f.exists() else pd.DataFrame()
    cal = cal[cal["method"].fillna("").str.startswith("manual")] if len(cal) else cal
    if cal.empty:
        abort(400, "calibrate at least one frame first (Calibration screen)")
    run = WORK / gid / f"run_{int(start_ms)}_{int(end_ms)}"
    run.mkdir(parents=True, exist_ok=True)
    for old in [*run.glob("det_*.parquet"), *run.glob("motion_*.parquet")]:   # leftovers of a failed run
        old.unlink()
    seeds = [{"video_ms": float(r.start_video_ms), "H": json.loads(r.h_json)} for r in cal.itertuples()]
    (run / "seeds.json").write_text(json.dumps(seeds))
    f0, f1 = int(start_ms / 1000 * fps), int(end_ms / 1000 * fps)
    py = sys.executable
    tc = str(SRC / "track_clip.py")
    model_path = best_model()
    steps = [
        [py, tc, "detect", "--clip", str(video), "--out", str(run), "--start", str(f0), "--end", str(f1),
         "--step", "1", "--model", str(model_path)],
        [py, tc, "calibrate", "--clip", str(video), "--out", str(run), "--seeds", str(run / "seeds.json")],
        [py, tc, "track", "--clip", str(video), "--out", str(run), "--no-render"],
        [py, str(SRC / "import_tracking.py"), gid, "--run", str(run), "--clip-start-s", "0",
         "--label", model_path.stem, "--fps", str(fps)],
        [py, str(SRC / "identify_players.py"), gid, "--video", str(video)],
    ]
    job = start_job(gid, steps, ROOT, ["Detecting players and ball", "Calibrating the court", "Tracking",
                                       "Saving to the universe", "Identifying players"])
    job["range"] = [start_ms, end_ms]
    job["model"] = model_path.name
    return jsonify(job), 202

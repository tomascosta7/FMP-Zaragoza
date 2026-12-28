"""Zaragoza Tracking Studio — Flask API (and server for the built React app).

Reads the Zaragoza Universe (data/zaragoza_universe) and the processed FEB data. One origin:
the API lives under /api, the React build is served from studio/frontend/dist.

Run (from the FMP-Zaragoza folder):
    python studio/backend/app.py            # http://localhost:5050
Environment:
    PORT          port (default 5050)
    ZGZ_PATH_MAP  optional "from=>to" prefix rewrite for video paths (e.g. when running in a VM)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from flask import Flask, abort, jsonify, request, send_file, send_from_directory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import JOBS, map_path, player_photo_file, player_photo_url, start_job  # noqa: E402
from calibration import bp as calibration_bp  # noqa: E402
from process import bp as process_bp  # noqa: E402
from review import bp as review_bp  # noqa: E402
from labelling import bp as labelling_bp  # noqa: E402
from analysis import bp as analysis_bp  # noqa: E402
from tracking_api import bp as tracking_bp  # noqa: E402
from assists_api import bp as assists_bp  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "universe"
SEASON = "2026-27"
PROCESSED = ROOT / "data" / "zaragoza_universe" / f"season={SEASON}" / "processed"
FEB = ROOT / "data" / "processed" / "feb"
DIST = ROOT / "studio" / "frontend" / "dist"
TEAM_ASSETS = ROOT / "assets" / "teams"

app = Flask(__name__, static_folder=None)
app.register_blueprint(labelling_bp)
app.register_blueprint(calibration_bp)
app.register_blueprint(process_bp)
app.register_blueprint(review_bp)
app.register_blueprint(analysis_bp)
app.register_blueprint(tracking_bp)
app.register_blueprint(assists_bp)


def clean(df: pd.DataFrame) -> list[dict]:
    """DataFrame -> JSON-safe records (NaN/NA -> None)."""
    return json.loads(df.to_json(orient="records", date_format="iso"))


def game_dir(gid: str) -> Path:
    d = PROCESSED / "games" / f"game_id={gid}"
    if not d.exists():
        abort(404, f"game {gid} not found")
    return d


def read(gid: str, table: str, columns: list[str] | None = None) -> pd.DataFrame:
    f = game_dir(gid) / f"{table}.parquet"
    return pd.read_parquet(f, columns=columns) if f.exists() else pd.DataFrame()


# ----------------------------------------------------------------------------- API
@app.get("/api/players/<int:pid>/photo")
def player_photo(pid: int):
    f = player_photo_file(pid)
    if not f:
        abort(404)
    resp = send_file(f, max_age=7 * 24 * 3600)
    return resp


@app.get("/api/health")
def health():
    return jsonify({"status": "ok", "app": "Zaragoza Tracking Studio", "time": datetime.now(timezone.utc).isoformat()})


@app.get("/api/games")
def games():
    f = PROCESSED / "catalog" / "games.parquet"
    if not f.exists():
        return jsonify([])
    g = pd.read_parquet(f).sort_values("date", ascending=False)
    return jsonify(clean(g))


@app.get("/api/games/<gid>")
def game(gid: str):
    d = game_dir(gid)
    summary = json.loads((d / "summary.json").read_text())
    vs = read(gid, "video_sources")
    q = read(gid, "quality_intervals")
    tracked = q[q["has_tracking"].fillna(False)] if len(q) else q
    players = pd.read_parquet(PROCESSED / "catalog" / "players.parquet")
    rosters = pd.read_parquet(PROCESSED / "catalog" / "rosters.parquet")
    ro = rosters[rosters["game_id"] == gid].merge(players[["player_id", "player_name", "photo_url"]], on="player_id")
    ro["photo_url"] = ro["player_id"].map(player_photo_url)  # local copy only; the catalog keeps the FEB source URL
    return jsonify({**summary,
                    "video": clean(vs)[0] if len(vs) else None,
                    "tracking_windows": clean(tracked[["start_video_ms", "end_video_ms", "reason"]]) if len(tracked) else [],
                    "roster": clean(ro.sort_values(["team_id", "jersey"]))})


@app.get("/api/games/<gid>/events")
def events(gid: str):
    ev = read(gid, "official_events")
    cols = ["event_id", "period", "game_clock", "elapsed_s", "video_time_ms", "event_type", "subtype", "description",
            "team_id", "team", "player_id", "made", "score_home", "score_away", "x", "y"]
    return jsonify(clean(ev[cols]))


@app.get("/api/games/<gid>/possessions")
def possessions(gid: str):
    po = read(gid, "possessions")
    return jsonify(clean(po.drop(columns=["schema_version", "season", "game_id"])))


@app.get("/api/games/<gid>/tracking")
def tracking(gid: str):
    """Players per frame in [start_ms, end_ms] of video time: [{t, period, clock_s, players:[...]}]."""
    start = float(request.args.get("start_ms", 0))
    end = float(request.args.get("end_ms", 1e12))
    pt = read(gid, "player_tracking")
    if pt.empty:
        return jsonify([])
    pt = pt[(pt["video_time_ms"] >= start) & (pt["video_time_ms"] <= end) & pt["spatial_valid"].fillna(False)]
    fr = read(gid, "tracking_frames").set_index("frame_index")
    rosters = pd.read_parquet(PROCESSED / "catalog" / "rosters.parquet")
    jersey = rosters[rosters["game_id"] == gid].set_index("player_id")["jersey"].astype(str).to_dict()
    out = []
    for fi, g in pt.groupby("frame_index"):
        out.append({"frame": int(fi), "t": float(g["video_time_ms"].iloc[0]),
                    "period": int(fr.at[fi, "period"]) if fi in fr.index else None,
                    "clock_s": float(fr.at[fi, "clock_s"]) if fi in fr.index else None,
                    "players": [{"track_id": int(r.track_id), "team_id": None if pd.isna(r.team_id) else int(r.team_id),
                                 "player_id": None if pd.isna(r.player_id) else int(r.player_id),
                                 "x": round(float(r.x), 2), "y": round(float(r.y), 2),
                                 "speed": None if pd.isna(r.speed_ms) else round(float(r.speed_ms), 2),
                                 "jersey": None if pd.isna(r.player_id) else jersey.get(int(r.player_id)),
                                 "role": r.id_method} for r in g.itertuples()]})
    return jsonify(out)


@app.get("/api/games/<gid>/analytics")
def analytics(gid: str):
    game_dir(gid)
    sys.path.insert(0, str(SRC))
    import tracking_metrics
    res = tracking_metrics.compute(gid)
    players = pd.read_parquet(PROCESSED / "catalog" / "players.parquet")
    rosters = pd.read_parquet(PROCESSED / "catalog" / "rosters.parquet")
    ro = rosters[rosters["game_id"] == gid].merge(players[["player_id", "player_name"]], on="player_id")
    info = ro.set_index("player_id")[["player_name", "jersey"]].to_dict("index")
    for p in res["players"]:
        p.update(info.get(p["player_id"], {}))
    return jsonify(res)


@app.get("/api/games/<gid>/video")
def video(gid: str):
    vs = read(gid, "video_sources")
    if vs.empty:
        abort(404, "no video registered")
    p = map_path(vs["local_path"].iloc[0])
    if not p.exists():
        abort(404, f"video file not found: {p}")
    return send_file(p, mimetype="video/mp4", conditional=True)


@app.get("/api/teams/<int:team_id>/crest")
def crest(team_id: int):
    teams = pd.read_parquet(PROCESSED / "catalog" / "teams.parquet")
    name = teams.loc[teams["team_id"] == team_id, "name"]
    if name.empty:
        abort(404)
    slug = "-".join(name.iloc[0].lower().replace(".", "").split())
    for ext in ("png", "svg", "jpg", "webp"):
        f = TEAM_ASSETS / f"{slug}.{ext}"
        if f.exists():
            return send_file(f)
    abort(404)


@app.get("/api/competitions/<name>/logo")
def competition_logo(name: str):
    slug = {"LF ENDESA": "lf-endesa", "EUROLEAGUE WOMEN": "euroleague-women"}.get(name.upper(),
                                                                                "-".join(name.lower().split()))
    for ext in ("png", "jpg", "svg", "webp"):
        f = ROOT / "assets" / "competitions" / f"{slug}.{ext}"
        if f.exists():
            return send_file(f)
    abort(404)


# ----------------------------------------------------------------------------- import new games
@app.get("/api/feb/games")
def feb_games():
    """LF Endesa calendar (from the FEB scraper) with what is already available locally."""
    cal = pd.read_csv(FEB / "calendar_2026.csv")
    team = request.args.get("team", "ZARAGOZA").upper()
    cal = cal[cal["home"].str.contains(team, na=False) | cal["away"].str.contains(team, na=False)]
    built = set()
    if (PROCESSED / "catalog" / "games.parquet").exists():
        built = set(pd.read_parquet(PROCESSED / "catalog" / "games.parquet")["source_game_id"].dropna().astype(int))
    cal = cal.assign(has_feb_data=cal["game_id"].map(lambda g: (FEB / f"{g}_pbp.csv").exists()),
                     in_studio=cal["game_id"].isin(built))
    return jsonify(clean(cal.sort_values("round")))


@app.post("/api/games/import")
def import_game():
    body = request.get_json(force=True)
    fid = int(body["feb_game_id"])
    video_path = (body.get("video_path") or "").strip()
    py = sys.executable
    steps = []
    if not (FEB / f"{fid}_pbp.csv").exists():
        steps += [[py, "src/scrapers/feb_scraper.py", str(fid)], [py, "src/parse_feb.py", str(fid)],
                  [py, "src/possessions.py"]]
    build = [py, str(SRC / "build_game.py"), str(fid)]
    if video_path:
        vp = map_path(video_path)
        if not vp.exists():
            abort(400, f"video not found: {video_path}")
        build += ["--video", str(vp), "--video-record-path", video_path]
    steps.append(build)
    if video_path:
        steps.append([py, str(SRC / "video_sync.py"), f"FEB_{fid}", "--video", str(map_path(video_path))])
    steps.append([py, str(SRC / "validate_universe.py")])
    return jsonify(start_job(f"FEB_{fid}", steps, ROOT)), 202


@app.get("/api/jobs/<job_id>")
def job(job_id: str):
    if job_id not in JOBS:
        abort(404)
    return jsonify(JOBS[job_id])


# ----------------------------------------------------------------------------- frontend
@app.get("/")
@app.get("/<path:path>")
def frontend(path: str = ""):
    if path.startswith("api/"):
        abort(404)
    f = DIST / path
    if path and f.exists() and f.is_file():
        return send_from_directory(DIST, path)
    if (DIST / "index.html").exists():
        return send_from_directory(DIST, "index.html")
    return "Frontend not built yet: cd studio/frontend && npm install && npm run build", 503


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5050)), debug=False, threaded=True)

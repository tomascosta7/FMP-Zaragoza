"""Calibration API: manual court calibration of a few frames ("seeds").

The user pairs points of a broadcast frame with known FIBA court points; the homography is solved
(RANSAC, >= 4 pairs), snapped onto the painted court lines (court_calib.refine) and saved in the
game's camera_calibration table. The tracker starts from these seeds and re-localises on them
after camera cuts.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
from flask import Blueprint, abort, jsonify, request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "universe"))
from schema import SCHEMA_VERSION, SEASON, TABLES, conform  # noqa: E402

PROCESSED = ROOT / "data" / "zaragoza_universe" / f"season={SEASON}" / "processed"
bp = Blueprint("calibration", __name__)

L, W = 28.0, 15.0


def keypoints() -> list[dict]:
    """Named FIBA court points (metres) that are easy to recognise on a broadcast frame."""
    pts = [("Corner near-left", 0, 0), ("Corner far-left", 0, W), ("Corner near-right", L, 0), ("Corner far-right", L, W),
           ("Centre line near", L / 2, 0), ("Centre line far", L / 2, W), ("Centre circle near", L / 2, W / 2 - 1.8),
           ("Centre circle far", L / 2, W / 2 + 1.8)]
    for side, bx, sgn in (("left", 0.0, 1), ("right", L, -1)):
        ft = bx + sgn * 5.8
        rim = bx + sgn * 1.575
        dy = W / 2 - 0.9
        arc_x = rim + sgn * np.sqrt(6.75 ** 2 - dy ** 2)
        pts += [(f"Key baseline near ({side})", bx, W / 2 - 2.45), (f"Key baseline far ({side})", bx, W / 2 + 2.45),
                (f"FT line near ({side})", ft, W / 2 - 2.45), (f"FT line far ({side})", ft, W / 2 + 2.45),
                (f"FT circle top ({side})", ft + sgn * 1.8, W / 2),
                (f"3-pt corner baseline near ({side})", bx, 0.9), (f"3-pt corner baseline far ({side})", bx, W - 0.9),
                (f"3-pt line/arc join near ({side})", arc_x, 0.9), (f"3-pt line/arc join far ({side})", arc_x, W - 0.9),
                (f"3-pt arc top ({side})", rim + sgn * 6.75, W / 2)]
    return [{"name": n, "x": round(float(x), 3), "y": round(float(y), 3)} for n, x, y in pts]


def _gdir(gid: str) -> Path:
    d = PROCESSED / "games" / f"game_id={gid}"
    if not d.exists():
        abort(404)
    return d


@bp.get("/api/court/keypoints")
def court_keypoints():
    return jsonify(keypoints())


@bp.get("/api/games/<gid>/periods")
def periods(gid: str):
    a = pd.read_parquet(_gdir(gid) / "video_anchors.parquet")
    g = a.groupby("period")["video_time_ms"].agg(["min", "max"]).reset_index()
    return jsonify([{"period": int(r.period), "start_ms": float(r["min"]), "end_ms": float(r["max"])} for _, r in g.iterrows()])


@bp.get("/api/games/<gid>/calibration")
def seeds(gid: str):
    f = _gdir(gid) / "camera_calibration.parquet"
    df = pd.read_parquet(f) if f.exists() else pd.DataFrame()
    if df.empty:
        return jsonify([])
    df = df[df["method"].fillna("").str.startswith("manual")]
    return jsonify([{"id": r.homography_id, "video_ms": float(r.start_video_ms), "H": json.loads(r.h_json),
                     "method": r.method} for r in df.itertuples()])


@bp.post("/api/games/<gid>/calibration/solve")
def solve(gid: str):
    from labelling import _frame_jpg            # same cached frame images as the labelling screen
    import court_calib
    body = request.get_json(force=True)
    t = int(body["t"])
    pairs = body.get("pairs", [])
    if len(pairs) < 4:
        abort(400, "need at least 4 point pairs")
    court = np.array([p["court"] for p in pairs], float)
    img_pts = np.array([p["img"] for p in pairs], float)
    H, inl = cv2.findHomography(court, img_pts, cv2.RANSAC if len(pairs) > 4 else 0, 8.0)
    if H is None:
        abort(400, "could not solve: check that the points are not all on one line")
    q = cv2.perspectiveTransform(court.reshape(-1, 1, 2), H).reshape(-1, 2)
    err = np.hypot(*(q - img_pts).T)
    frame = cv2.imread(str(_frame_jpg(gid, t)))
    Hr, info = court_calib.refine(frame, H / H[2, 2])
    return jsonify({"H": (H / H[2, 2]).tolist(), "H_refined": Hr.tolist(), "refine": info,
                    "errors_px": [round(float(e), 1) for e in err], "mean_error_px": round(float(err.mean()), 1)})


@bp.post("/api/games/<gid>/calibration")
def save(gid: str):
    body = request.get_json(force=True)
    t, H = float(body["t"]), np.array(body["H"], float)
    d = _gdir(gid)
    f = d / "camera_calibration.parquet"
    old = pd.read_parquet(f) if f.exists() else pd.DataFrame()
    hid = f"{gid}_S{int(t)}"
    vs = pd.read_parquet(d / "video_sources.parquet")
    row = {"schema_version": SCHEMA_VERSION, "season": SEASON, "game_id": gid, "homography_id": hid,
           "video_id": vs["video_id"].iloc[0] if len(vs) else None, "start_video_ms": t, "end_video_ms": t,
           "h_json": json.dumps(H.tolist()), "reprojection_error_m": None,
           "method": "manual_keypoints" + ("+lines" if body.get("refined") else "")
                     + (f" (mean click error {body['error_px']} px)" if body.get("error_px") is not None else "")}
    if len(old):
        old = old[old["homography_id"] != hid]
    conform(pd.concat([old, pd.DataFrame([row])]) if len(old) else pd.DataFrame([row]),
            TABLES["camera_calibration"]).to_parquet(f, index=False)
    return jsonify({"ok": True, "id": hid})


@bp.delete("/api/games/<gid>/calibration/<hid>")
def delete(gid: str, hid: str):
    f = _gdir(gid) / "camera_calibration.parquet"
    df = pd.read_parquet(f)
    df[df["homography_id"] != hid].to_parquet(f, index=False)
    return jsonify({"ok": True})

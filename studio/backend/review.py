"""Review API: who is who. Chains of stitched tracks, candidates from the official lineups,
jersey-OCR suggestions, manual assignment, applied to player_tracking."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import pandas as pd
from flask import Blueprint, abort, jsonify, request, send_file

from common import player_photo_url, start_job

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import player_bio  # noqa: E402  (manual bio + FEB page, joined on the FEB player id)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "universe"))
SEASON = "2026-27"
UNIVERSE = ROOT / "data" / "zaragoza_universe"
PROCESSED = UNIVERSE / f"season={SEASON}" / "processed"
bp = Blueprint("review", __name__)


def _ldir(gid: str) -> Path:
    d = UNIVERSE / "labels" / gid
    d.mkdir(parents=True, exist_ok=True)
    return d


def _chains(gid: str) -> list[dict]:
    f = _ldir(gid) / "identities.json"
    return json.loads(f.read_text())["chains"] if f.exists() else []


@bp.get("/api/games/<gid>/review")
def review(gid: str):
    chains = _chains(gid)
    assign = json.loads((_ldir(gid) / "assignments.json").read_text()) if (_ldir(gid) / "assignments.json").exists() else {}
    looks = _ldir(gid) / "looks.json"                       # names given automatically (appearance.py)
    auto = json.loads(looks.read_text()) if looks.exists() else {}
    players = pd.read_parquet(PROCESSED / "catalog" / "players.parquet")
    rosters = pd.read_parquet(PROCESSED / "catalog" / "rosters.parquet")
    ro = rosters[rosters["game_id"] == gid].merge(players[["player_id", "player_name", "photo_url"]], on="player_id")
    ro["photo_url"] = ro["player_id"].map(player_photo_url)  # local copy only (assets/players)
    bios = ro["player_id"].map(lambda i: player_bio.bio_by_player_id(i) or {})
    # object dtype keeps None (JSON null) instead of NaN for unknown values
    ro["position"] = pd.Series([b.get("position") for b in bios], index=ro.index, dtype=object)
    ro["height_cm"] = pd.Series([b.get("height_cm") for b in bios], index=ro.index, dtype=object)
    names = ro.set_index("player_id")[["player_name", "jersey", "team_id", "photo_url", "position", "height_cm"]].to_dict("index")
    for ch in chains:
        got = [assign[str(t)] for t in ch["tracks"] if str(t) in assign]
        got = got or [auto[str(t)] for t in ch["tracks"] if str(t) in auto]
        ch["assigned"] = max(set(got), key=got.count) if got else None
    return jsonify({"chains": chains, "players": {int(k): v for k, v in names.items()}})


@bp.post("/api/games/<gid>/review/identify")
def run_identify(gid: str):
    py = sys.executable
    job = start_job(gid, [[py, str(ROOT / "src" / "universe" / "identify_players.py"), gid]], ROOT,
                    ["Stitching tracks, lineups and jersey numbers"])
    return jsonify(job), 202


@bp.put("/api/games/<gid>/review/chain/<cid>")
def assign_chain(gid: str, cid: str):
    import identify_players
    pid = request.get_json(force=True).get("player_id")
    ch = next((c for c in _chains(gid) if c["chain_id"] == cid), None)
    if ch is None:
        abort(404)
    f = _ldir(gid) / "assignments.json"
    assign = json.loads(f.read_text()) if f.exists() else {}
    for t in ch["tracks"]:
        if pid is None:
            assign.pop(str(t), None)
        else:
            assign[str(t)] = int(pid)
    f.write_text(json.dumps(assign, indent=1))
    # Also keep the name as boxes, so it is found again after a new tracking run.
    af = _ldir(gid) / "name_anchors.json"
    boxes = identify_players.load_boxes(gid)
    mine = boxes[boxes["track_id"].isin(ch["tracks"])]
    here = set(zip(mine["frame_index"].astype(int), mine["x0"].round(1)))
    old = [a for a in (json.loads(af.read_text()) if af.exists() else []) if (a["frame"], round(a["box"][0], 1)) not in here]
    af.write_text(json.dumps(old + (identify_players.track_anchors(boxes, ch["tracks"], pid) if pid is not None else [])))
    return jsonify(identify_players.apply(gid))


@bp.get("/api/games/<gid>/review/chain/<cid>/boxes")
def chain_boxes(gid: str, cid: str):
    ch = next((c for c in _chains(gid) if c["chain_id"] == cid), None)
    if ch is None:
        abort(404)
    bdir = UNIVERSE / "_work" / gid / "boxes"
    b = pd.concat([pd.read_parquet(x) for x in sorted(bdir.glob("*.parquet"))])
    b = b[b["track_id"].isin(ch["tracks"])].sort_values("video_time_ms")
    return jsonify([{"t": float(r.video_time_ms), "box": [round(float(r.x0), 1), round(float(r.y0), 1),
                                                          round(float(r.x1), 1), round(float(r.y1), 1)]}
                    for r in b.itertuples()])


@bp.get("/api/games/<gid>/review/thumb/<cid>.jpg")
def thumb(gid: str, cid: str):
    from labelling import _frame_jpg
    ch = next((c for c in _chains(gid) if c["chain_id"] == cid), None)
    if ch is None or not ch.get("thumb"):
        abort(404)
    out = _ldir(gid) / "thumbs" / f"{cid}_{ch['tracks'][0]}.jpg"     # chain ids change when re-identified
    if not out.exists():
        img = cv2.imread(str(_frame_jpg(gid, int(ch["thumb"]["frame"]) * 40)))
        x0, y0, x1, y1 = ch["thumb"]["box"]
        w, h = x1 - x0, y1 - y0
        crop = img[max(0, int(y0 - 0.1 * h)):int(y1 + 0.05 * h), max(0, int(x0 - 0.35 * w)):int(x1 + 0.35 * w)]
        crop = cv2.resize(crop, (int(crop.shape[1] * 160 / max(1, crop.shape[0])), 160))
        out.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(out), crop)
    return send_file(out, mimetype="image/jpeg")

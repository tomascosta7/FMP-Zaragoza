"""Labelling API: frames from the broadcast video, model pre-detections with class suggestions,
labels saved per game, and export to a YOLO training dataset.

Classes: 0 zaragoza, 1 opponent, 2 referee, 3 ball.
Storage: data/zaragoza_universe/labels/<game_id>/{frames.json, labels.json, images/<t>.jpg}
"""
from __future__ import annotations

import json
import random
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
from flask import Blueprint, abort, jsonify, request, send_file

from common import map_path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "universe"))
SEASON = "2026-27"
UNIVERSE = ROOT / "data" / "zaragoza_universe"
PROCESSED = UNIVERSE / f"season={SEASON}" / "processed"
LABELS = UNIVERSE / "labels"
DATASETS = UNIVERSE / "datasets"
CLASSES = ["zaragoza", "opponent", "referee", "ball"]

bp = Blueprint("labelling", __name__)
_detector = None
_lock = threading.Lock()


def _video(gid: str) -> Path:
    f = PROCESSED / "games" / f"game_id={gid}" / "video_sources.parquet"
    if not f.exists():
        abort(404, "no video registered")
    p = map_path(pd.read_parquet(f)["local_path"].iloc[0])
    if not p.exists():
        abort(404, f"video not found: {p}")
    return p


def _dir(gid: str) -> Path:
    d = LABELS / gid
    (d / "images").mkdir(parents=True, exist_ok=True)
    return d


def _load(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def _save(path: Path, value) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=1), encoding="utf-8")
    tmp.replace(path)


def _frame_jpg(gid: str, t_ms: int) -> Path:
    out = _dir(gid) / "images" / f"{t_ms}.jpg"
    if not out.exists():
        video = _video(gid)
        ok = False
        if shutil.which("ffmpeg"):
            r = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{t_ms / 1000:.3f}", "-i", str(video),
                                "-frames:v", "1", "-q:v", "2", str(out)])
            ok = r.returncode == 0 and out.exists()
        if not ok:  # no ffmpeg on this machine: read the frame with OpenCV
            cap = cv2.VideoCapture(str(video))
            cap.set(cv2.CAP_PROP_POS_MSEC, t_ms)
            got, img = cap.read()
            cap.release()
            if not got:
                abort(500, f"could not read frame at {t_ms} ms from {video}")
            cv2.imwrite(str(out), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return out


def _get_detector():
    global _detector
    with _lock:
        if _detector is None:
            from track_clip import Detector
            models = (sorted((ROOT / "models").glob("zgz_detector_v*.onnx"))[-1:]
                      or sorted((ROOT / "models").glob("yolo11s_1280x736.onnx")) or sorted((ROOT / "models").glob("*.onnx")))
            _detector = Detector(models[0])
    return _detector


def _torso(img: np.ndarray, b) -> list[float] | None:
    x0, y0, x1, y1 = b
    h, w = y1 - y0, x1 - x0
    crop = img[int(y0 + 0.18 * h):int(y0 + 0.5 * h), int(x0 + 0.25 * w):int(x1 - 0.25 * w)]
    if crop.size == 0:
        return None
    return np.median(cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(float), axis=0).tolist()


def _prototypes(labels: dict) -> dict[int, np.ndarray]:
    """Mean torso colour per player class from the frames already labelled in this game."""
    acc: dict[int, list] = {0: [], 1: [], 2: []}
    for fr in labels.values():
        for b in fr["boxes"]:
            if b.get("cls") in acc and b.get("colour"):
                acc[b["cls"]].append(b["colour"])
    return {c: np.mean(v, axis=0) for c, v in acc.items() if len(v) >= 5}


@bp.post("/api/games/<gid>/labelling/sample")
def sample(gid: str):
    """Pick frames of live play (scorebug visible = main broadcast camera), spread over the game."""
    n = int((request.get_json(silent=True) or {}).get("n", 300))
    anchors = pd.read_parquet(PROCESSED / "games" / f"game_id={gid}" / "video_anchors.parquet")
    times = anchors["video_time_ms"].to_numpy()
    rng = random.Random(7)
    picks = sorted(rng.sample(list(times), min(n, len(times))))
    # Small random offset (0-1.6 s) so frames are not all on keyframes.
    frames = [int(t + rng.randint(0, 40) * 40) for t in picks]
    d = _dir(gid)
    _save(d / "frames.json", {"created_utc": datetime.now(timezone.utc).isoformat(), "frames": frames})
    return jsonify({"frames": len(frames)})


@bp.get("/api/games/<gid>/labelling")
def status(gid: str):
    d = _dir(gid)
    frames = _load(d / "frames.json", {"frames": []})["frames"]
    labels = _load(d / "labels.json", {})
    counts = {c: 0 for c in CLASSES}
    for fr in labels.values():
        for b in fr["boxes"]:
            counts[CLASSES[b["cls"]]] += 1
    return jsonify({"frames": frames, "labelled": sorted(int(k) for k in labels), "counts": counts, "classes": CLASSES})


@bp.get("/api/games/<gid>/labelling/image/<int:t_ms>")
def image(gid: str, t_ms: int):
    return send_file(_frame_jpg(gid, t_ms), mimetype="image/jpeg")


@bp.get("/api/games/<gid>/labelling/frame/<int:t_ms>")
def frame(gid: str, t_ms: int):
    """Saved labels for the frame, or model detections with a suggested class."""
    d = _dir(gid)
    labels = _load(d / "labels.json", {})
    if str(t_ms) in labels:
        return jsonify({"t": t_ms, "saved": True, "boxes": labels[str(t_ms)]["boxes"]})
    img = cv2.imread(str(_frame_jpg(gid, t_ms)))
    det = _get_detector()(img, conf=0.3)
    protos = _prototypes(labels)
    boxes = []
    for x0, y0, x1, y1, conf, cls in det.tolist():
        cls = int(cls)                           # unified classes: 0 zgz, 1 opp, 2 ref, 3 ball, 9 person
        if cls != 3 and (y1 - y0) < 35:          # tiny people: crowd far away
            continue
        b = {"x0": round(x0, 1), "y0": round(y0, 1), "x1": round(x1, 1), "y1": round(y1, 1),
             "conf": round(conf, 3), "cls": None, "suggested": None}
        if cls in (0, 1, 2, 3):                  # our trained model already knows the class
            b["suggested"] = cls
            if cls != 3:
                b["colour"] = _torso(img, (x0, y0, x1, y1))
        else:
            col = _torso(img, (x0, y0, x1, y1))
            b["colour"] = col
            if col is not None and protos:
                c = min(protos, key=lambda k: np.linalg.norm((np.array(col) - protos[k]) * [1, 2.5, 2.5]))
                b["suggested"] = int(c)
        boxes.append(b)
    return jsonify({"t": t_ms, "saved": False, "boxes": boxes, "width": img.shape[1], "height": img.shape[0]})


@bp.put("/api/games/<gid>/labelling/frame/<int:t_ms>")
def save(gid: str, t_ms: int):
    body = request.get_json(force=True)
    boxes = [b for b in body.get("boxes", []) if b.get("cls") in (0, 1, 2, 3)]
    img = cv2.imread(str(_frame_jpg(gid, t_ms)))
    for b in boxes:                                 # keep the torso colour for suggestions
        if b["cls"] != 3 and not b.get("colour"):
            b["colour"] = _torso(img, (b["x0"], b["y0"], b["x1"], b["y1"]))
        b.pop("suggested", None)
    d = _dir(gid)
    labels = _load(d / "labels.json", {})
    labels[str(t_ms)] = {"boxes": boxes, "saved_utc": datetime.now(timezone.utc).isoformat()}
    _save(d / "labels.json", labels)
    return jsonify({"ok": True, "boxes": len(boxes), "labelled": len(labels)})


@bp.post("/api/labelling/export")
def export():
    """All labelled frames of all games -> YOLO dataset (80 % train / 20 % val, split by frame)."""
    name = (request.get_json(silent=True) or {}).get("name", "zgz_v1")
    out = DATASETS / name
    for sub in ("images/train", "images/val", "labels/train", "labels/val"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    n = {"train": 0, "val": 0, "boxes": 0}
    rng = random.Random(11)
    for gdir in sorted(LABELS.glob("*")):
        labels = _load(gdir / "labels.json", {})
        for t, fr in sorted(labels.items()):
            split = "val" if rng.random() < 0.2 else "train"
            src = gdir / "images" / f"{t}.jpg"
            img = cv2.imread(str(src))
            h, w = img.shape[:2]
            stem = f"{gdir.name}_{t}"
            shutil.copy(src, out / "images" / split / f"{stem}.jpg")
            lines = []
            for b in fr["boxes"]:
                cx, cy = (b["x0"] + b["x1"]) / 2 / w, (b["y0"] + b["y1"]) / 2 / h
                bw, bh = (b["x1"] - b["x0"]) / w, (b["y1"] - b["y0"]) / h
                lines.append(f"{b['cls']} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}")
            (out / "labels" / split / f"{stem}.txt").write_text("\n".join(lines))
            n[split] += 1
            n["boxes"] += len(lines)
    (out / "data.yaml").write_text(
        f"path: {out}\ntrain: images/train\nval: images/val\nnames:\n" +
        "".join(f"  {i}: {c}\n" for i, c in enumerate(CLASSES)), encoding="utf-8")
    return jsonify({"dataset": str(out.relative_to(ROOT)), **n})

"""Labelled frames -> YOLO dataset. Validation is split by time blocks (not at random),
so near-identical consecutive frames never sit on both sides of the split.

Ball boxes are tightened to the orange blob inside them (export only; labels.json is never changed).
When no clear blob is found (ball hidden or blurred) the labelled box is kept.

Usage: python src/universe/export_dataset.py [name=zgz_v2] [val_every=5] [tighten_ball=1]
Output: data/zaragoza_universe/datasets/<name>/ (images, labels, data.yaml, manifest.json)
"""
from __future__ import annotations
import json, shutil, sys
from datetime import datetime, timezone
from pathlib import Path
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
U = ROOT / "data" / "zaragoza_universe"
CLASSES = ["zaragoza", "opponent", "referee", "ball"]


def tighten_ball(hsv: np.ndarray, x0: float, y0: float, x1: float, y1: float):
    """Tight box around the orange blob nearest the centre of a ball box, or None."""
    X0, Y0, X1, Y1 = int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))
    roi = hsv[Y0:Y1, X0:X1]
    if roi.size == 0:
        return None
    m = cv2.inRange(roi, (3, 90, 90), (22, 255, 255))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, _, st, cen = cv2.connectedComponentsWithStats(m)
    c = np.array([X1 - X0, Y1 - Y0]) / 2
    cand = [(np.linalg.norm(cen[k] - c), k) for k in range(1, n) if st[k, 4] >= 20]
    if not cand:
        return None
    bx, by, bw, bh = st[min(cand)[1], :4]
    if max(bw, bh) / max(1, min(bw, bh)) >= 1.8 or bw * bh >= 0.9 * (X1 - X0) * (Y1 - Y0):
        return None
    return X0 + bx - 1, Y0 + by - 1, X0 + bx + bw + 1, Y0 + by + bh + 1


def main(name="zgz_v2", val_every="5", tighten="1"):
    val_every, tighten = int(val_every), tighten == "1"
    out = U / "datasets" / name
    if out.exists():
        shutil.rmtree(out, ignore_errors=True)
    for sub in ("images/train", "images/val", "labels/train", "labels/val"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    man = {"created_utc": datetime.now(timezone.utc).isoformat(), "classes": CLASSES,
           "split": f"time blocks of 10 frames, every {val_every}th block -> val", "games": {},
           "ball_tightening": "orange blob inside the labelled box (export only)" if tighten else "off"}
    tight = {"ball_boxes": 0, "tightened": 0}
    n = {"train": 0, "val": 0}
    boxes = {s: [0] * 4 for s in n}
    for gdir in sorted((U / "labels").glob("*")):
        lf = gdir / "labels.json"
        if not lf.exists():
            continue
        labels = json.loads(lf.read_text())
        ts = sorted(labels, key=int)
        man["games"][gdir.name] = len(ts)
        for k, t in enumerate(ts):
            split = "val" if (k // 10) % val_every == val_every - 1 else "train"
            src = gdir / "images" / f"{t}.jpg"
            img = cv2.imread(str(src))
            h, w = img.shape[:2]
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV) if tighten else None
            stem = f"{gdir.name}_{t}"
            shutil.copy(src, out / "images" / split / f"{stem}.jpg")
            lines = []
            for b in labels[t]["boxes"]:
                x0, x1 = max(0, min(b["x0"], b["x1"])), min(w, max(b["x0"], b["x1"]))
                y0, y1 = max(0, min(b["y0"], b["y1"])), min(h, max(b["y0"], b["y1"]))
                if x1 - x0 < 2 or y1 - y0 < 2:
                    continue
                if b["cls"] == 3 and tighten:
                    tight["ball_boxes"] += 1
                    tb = tighten_ball(hsv, x0, y0, x1, y1)
                    if tb:
                        tight["tightened"] += 1
                        x0, y0, x1, y1 = max(0, tb[0]), max(0, tb[1]), min(w, tb[2]), min(h, tb[3])
                lines.append(f"{b['cls']} {(x0+x1)/2/w:.6f} {(y0+y1)/2/h:.6f} {(x1-x0)/w:.6f} {(y1-y0)/h:.6f}")
                boxes[split][b["cls"]] += 1
            (out / "labels" / split / f"{stem}.txt").write_text("\n".join(lines))
            n[split] += 1
    # no "path" key: Ultralytics then resolves train/val relative to this yaml (works on any machine)
    (out / "data.yaml").write_text("train: images/train\nval: images/val\nnames:\n" +
                                   "".join(f"  {i}: {c}\n" for i, c in enumerate(CLASSES)))
    man.update(ball_tightening_counts=tight, frames=n, boxes={s: dict(zip(CLASSES, v)) for s, v in boxes.items()})
    (out / "manifest.json").write_text(json.dumps(man, indent=1))
    print(json.dumps(man, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])

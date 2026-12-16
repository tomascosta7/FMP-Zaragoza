"""Labelled frames -> YOLO dataset. Validation is split by time blocks (not at random),
so near-identical consecutive frames never sit on both sides of the split.

Usage: python src/universe/export_dataset.py [name=zgz_v1] [val_every=5]
Output: data/zaragoza_universe/datasets/<name>/ (images, labels, data.yaml, manifest.json)
"""
from __future__ import annotations
import json, shutil, sys
from datetime import datetime, timezone
from pathlib import Path
import cv2

ROOT = Path(__file__).resolve().parents[2]
U = ROOT / "data" / "zaragoza_universe"
CLASSES = ["zaragoza", "opponent", "referee", "ball"]


def main(name="zgz_v1", val_every="5"):
    val_every = int(val_every)
    out = U / "datasets" / name
    if out.exists():
        shutil.rmtree(out, ignore_errors=True)
    for sub in ("images/train", "images/val", "labels/train", "labels/val"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    man = {"created_utc": datetime.now(timezone.utc).isoformat(), "classes": CLASSES,
           "split": f"time blocks of 10 frames, every {val_every}th block -> val", "games": {}}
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
            h, w = cv2.imread(str(src)).shape[:2]
            stem = f"{gdir.name}_{t}"
            shutil.copy(src, out / "images" / split / f"{stem}.jpg")
            lines = []
            for b in labels[t]["boxes"]:
                x0, x1 = max(0, min(b["x0"], b["x1"])), min(w, max(b["x0"], b["x1"]))
                y0, y1 = max(0, min(b["y0"], b["y1"])), min(h, max(b["y0"], b["y1"]))
                if x1 - x0 < 2 or y1 - y0 < 2:
                    continue
                lines.append(f"{b['cls']} {(x0+x1)/2/w:.6f} {(y0+y1)/2/h:.6f} {(x1-x0)/w:.6f} {(y1-y0)/h:.6f}")
                boxes[split][b["cls"]] += 1
            (out / "labels" / split / f"{stem}.txt").write_text("\n".join(lines))
            n[split] += 1
    # no "path" key: Ultralytics then resolves train/val relative to this yaml (works on any machine)
    (out / "data.yaml").write_text("train: images/train\nval: images/val\nnames:\n" +
                                   "".join(f"  {i}: {c}\n" for i, c in enumerate(CLASSES)))
    man.update(frames=n, boxes={s: dict(zip(CLASSES, v)) for s, v in boxes.items()})
    (out / "manifest.json").write_text(json.dumps(man, indent=1))
    print(json.dumps(man, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])

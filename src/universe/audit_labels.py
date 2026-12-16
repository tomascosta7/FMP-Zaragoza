"""Audit labelled frames before training. Flags suspicious boxes and writes a contact sheet to
check them by eye; never edits labels.

Rules (Girona game: Zaragoza dark kit, Girona white/yellow, referees grey):
  - more than 5 per team, 3 referees or 1 ball in a frame;
  - torso brightness against the kit (ZGZ bright / OPP dark) and colourful "referees";
  - ball boxes that are big (> 45 px) or elongated (ratio > 1.6): usually loose boxes;
  - duplicates (IoU > 0.7).
Flags are candidates, not errors: confirm on the contact sheet.

Usage: python src/universe/audit_labels.py [game_id]
Output: data/zaragoza_universe/labels/<game>/audit/{flags.json, flagged.jpg}
"""
from __future__ import annotations
import json, sys
from collections import Counter
from pathlib import Path
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
NAMES = ["ZGZ", "OPP", "REF", "BALL"]
MAX = {0: 5, 1: 5, 2: 3, 3: 1}


def iou(a, b):
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    i = max(0, x1 - x0) * max(0, y1 - y0)
    ar = lambda r: (r[2] - r[0]) * (r[3] - r[1])
    return i / (ar(a) + ar(b) - i + 1e-9)


def main(gid="FEB_2522854"):
    d = ROOT / "data" / "zaragoza_universe" / "labels" / gid
    labels = json.loads((d / "labels.json").read_text())
    order = json.loads((d / "frames.json").read_text())["frames"]
    num = {str(t): k + 1 for k, t in enumerate(order)}          # frame number shown in the Studio
    flags = []
    for t, fr in labels.items():
        img = cv2.imread(str(d / "images" / f"{t}.jpg"))
        H, W = img.shape[:2]
        lab, hsv = cv2.cvtColor(img, cv2.COLOR_BGR2LAB), cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        bx = [(b["cls"], (max(0, int(b["x0"])), max(0, int(b["y0"])), min(W, int(b["x1"])), min(H, int(b["y1"]))))
              for b in fr["boxes"]]
        add = lambda i, why: flags.append((num.get(t, 0), t, i, bx[i][0], why, bx[i][1]))
        for c, n in Counter(c for c, _ in bx).items():
            if n > MAX[c]:
                add([k for k, (cc, _) in enumerate(bx) if cc == c][-1], f"{n} {NAMES[c]} in frame")
        for i, (c, (x0, y0, x1, y1)) in enumerate(bx):
            w, h = x1 - x0, y1 - y0
            if c == 3:
                if max(w, h) > 45 or max(w, h) / max(1, min(w, h)) > 1.6:
                    add(i, f"ball box {w}x{h}")
                continue
            tx0, tx1, ty0, ty1 = x0 + int(.3 * w), x1 - int(.3 * w), y0 + int(.2 * h), y0 + int(.45 * h)
            if tx1 > tx0 and ty1 > ty0:
                L = np.median(lab[ty0:ty1, tx0:tx1, 0]); S = np.median(hsv[ty0:ty1, tx0:tx1, 1])
                if c == 0 and L > 150: add(i, "ZGZ with bright torso")
                if c == 1 and L < 105: add(i, "OPP with dark torso")
                if c == 2 and S > 80: add(i, "REF with colourful torso")
            for j in range(i + 1, len(bx)):
                if bx[j][0] != 3 and iou(bx[i][1], bx[j][1]) > 0.7: add(i, "duplicate")
    flags.sort()
    out = d / "audit"; out.mkdir(exist_ok=True)
    (out / "flags.json").write_text(json.dumps([dict(frame_no=f[0], t_ms=int(f[1]), box=f[2], cls=NAMES[f[3]], why=f[4])
                                                for f in flags], indent=1))
    tiles = []
    for n, t, i, c, why, (x0, y0, x1, y1) in flags:
        img = cv2.imread(str(d / "images" / f"{t}.jpg"))
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2; p = max(60, int(max(x1 - x0, y1 - y0) * .9))
        X0, Y0 = max(0, cx - p), max(0, cy - p); cr = img[Y0:cy + p, X0:cx + p].copy()
        cv2.rectangle(cr, (x0 - X0, y0 - Y0), (x1 - X0, y1 - Y0), (0, 255, 255), 2)
        cr = cv2.resize(cr, (160, 160)); cv2.rectangle(cr, (0, 0), (160, 18), (0, 0, 0), -1)
        cv2.putText(cr, f"#{n} {NAMES[c]}", (3, 13), cv2.FONT_HERSHEY_SIMPLEX, .45, (255, 255, 255), 1)
        tiles.append(cr)
    if tiles:
        cols = 10; rows = -(-len(tiles) // cols); m = np.full((rows * 162, cols * 162, 3), 255, np.uint8)
        for k, tl in enumerate(tiles):
            r, q = divmod(k, cols); m[r * 162:r * 162 + 160, q * 162:q * 162 + 160] = tl
        cv2.imwrite(str(out / "flagged.jpg"), m, [cv2.IMWRITE_JPEG_QUALITY, 85])
    print(f"{len(labels)} frames, {len(flags)} flags:", dict(Counter(f[4].split(' box')[0] if f[3] == 3 else f[4] for f in flags)))


if __name__ == "__main__":
    main(*sys.argv[1:])

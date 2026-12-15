"""Small ByteTrack-style multi-object tracker (no external tracking package needed).

- Constant-velocity prediction of each box (centre, size).
- Two association rounds like ByteTrack: high-confidence detections first, then low-confidence
  ones to keep tracks alive through occlusions.
- Hungarian assignment on 1 - IoU, gated.
- Tracks survive `max_lost` updates without a match; new tracks need `min_hits` matches to be
  reported (avoids one-frame ghosts).
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment


def iou(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    if len(a) == 0 or len(b) == 0:
        return np.zeros((len(a), len(b)))
    x0 = np.maximum(a[:, None, 0], b[None, :, 0]); y0 = np.maximum(a[:, None, 1], b[None, :, 1])
    x1 = np.minimum(a[:, None, 2], b[None, :, 2]); y1 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x1 - x0, 0, None) * np.clip(y1 - y0, 0, None)
    area = lambda r: (r[:, 2] - r[:, 0]) * (r[:, 3] - r[:, 1])
    return inter / (area(a)[:, None] + area(b)[None, :] - inter + 1e-9)


class _Track:
    def __init__(self, tid: int, box: np.ndarray, conf: float):
        self.id, self.box, self.conf = tid, box.astype(float), conf
        self.vel = np.zeros(4)
        self.hits, self.lost = 1, 0

    def predict(self) -> np.ndarray:
        return self.box + self.vel

    def update(self, box: np.ndarray, conf: float) -> None:
        new = box.astype(float)
        self.vel = 0.6 * self.vel + 0.4 * (new - self.box) / (self.lost + 1)
        self.box, self.conf = new, conf
        self.hits += 1
        self.lost = 0


class ByteTrackLite:
    def __init__(self, high: float = 0.5, low: float = 0.15, iou_gate: float = 0.2,
                 max_lost: int = 25, min_hits: int = 3):
        self.high, self.low, self.gate = high, low, iou_gate
        self.max_lost, self.min_hits = max_lost, min_hits
        self.tracks: list[_Track] = []
        self.next_id = 1

    def apply_camera(self, M: np.ndarray | None) -> None:
        """Move every track with the camera (M maps previous-frame pixels to current-frame pixels)."""
        if M is None:
            return
        for t in self.tracks:
            c = np.array([[t.box[0], t.box[1], 1], [t.box[2], t.box[3], 1]]) @ M.T
            c = c[:, :2] / c[:, 2:3]
            t.box = np.r_[c[0], c[1]]

    def _match(self, tracks, boxes):
        if not tracks or len(boxes) == 0:
            return [], list(range(len(tracks))), list(range(len(boxes)))
        cost = 1 - iou(np.array([t.predict() for t in tracks]), boxes)
        r, c = linear_sum_assignment(cost)
        pairs = [(i, j) for i, j in zip(r, c) if cost[i, j] <= 1 - self.gate]
        mt = {i for i, _ in pairs}; md = {j for _, j in pairs}
        return pairs, [i for i in range(len(tracks)) if i not in mt], [j for j in range(len(boxes)) if j not in md]

    def update(self, boxes: np.ndarray, conf: np.ndarray) -> list[tuple[int, np.ndarray, float]]:
        boxes, conf = np.asarray(boxes, float).reshape(-1, 4), np.asarray(conf, float)
        hi, lo = conf >= self.high, (conf >= self.low) & (conf < self.high)
        pairs, un_t, un_d = self._match(self.tracks, boxes[hi])
        hi_idx = np.where(hi)[0]
        for i, j in pairs:
            self.tracks[i].update(boxes[hi_idx[j]], conf[hi_idx[j]])
        rest = [self.tracks[i] for i in un_t]
        lo_idx = np.where(lo)[0]
        pairs2, un_t2, _ = self._match(rest, boxes[lo])
        for i, j in pairs2:
            rest[i].update(boxes[lo_idx[j]], conf[lo_idx[j]])
        for i in un_t2:
            t = rest[i]
            t.box = t.predict(); t.lost += 1
        for j in un_d:                                   # new tracks from unmatched high-confidence boxes
            self.tracks.append(_Track(self.next_id, boxes[hi_idx[j]], conf[hi_idx[j]]))
            self.next_id += 1
        self.tracks = [t for t in self.tracks if t.lost <= self.max_lost]
        return [(t.id, t.box.copy(), t.conf) for t in self.tracks if t.lost == 0 and t.hits >= self.min_hits]

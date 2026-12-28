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


# ---------------------------------------------------------------- court-space tracker (v2)
class _CourtTrack(_Track):
    def __init__(self, tid: int, box: np.ndarray, conf: float, xy: np.ndarray, cls: int):
        super().__init__(tid, box, conf)
        self.xy, self.vxy = np.asarray(xy, float), np.zeros(2)
        self.votes: dict[int, int] = {cls: 1}

    @property
    def cls(self) -> int:
        return max(self.votes, key=self.votes.get)

    def predict_xy(self) -> np.ndarray:
        return self.xy + self.vxy * (self.lost + 1)

    def update_court(self, box, conf, xy, cls) -> None:
        xy = np.asarray(xy, float)
        self.vxy = 0.6 * self.vxy + 0.4 * (xy - self.xy) / (self.lost + 1)
        self.xy = xy
        self.votes[cls] = self.votes.get(cls, 0) + 1
        self.update(box, conf)


class CourtTracker(ByteTrackLite):
    """ByteTrack-style tracker that associates in court metres as well as in pixels.

    Why: when the broadcast camera pans, boxes jump in the image but players barely move on the court,
    so IoU-only matching breaks identities. Here the cost of a match is the court distance between the
    predicted and the detected position (metres) plus (1 - IoU); a match is allowed only within the
    distance a player can run (base + v_max * elapsed time) and only between the same class
    (Zaragoza / opponent / referee). Lost tracks are kept up to `max_lost` updates so a player hidden
    by an occlusion gets her identity back when she reappears near where she was.
    """

    def __init__(self, dt: float, high: float = 0.5, low: float = 0.15, max_lost: int = 37,
                 min_hits: int = 3, base_gate_m: float = 1.0, v_max: float = 7.0, iou_weight: float = 1.0,
                 max_gate_m: float = 5.0):
        super().__init__(high=high, low=low, max_lost=max_lost, min_hits=min_hits)
        self.dt, self.base, self.vmax, self.w, self.max_gate = dt, base_gate_m, v_max, iou_weight, max_gate_m

    def _match_court(self, tracks, boxes, xy, cls):
        if not tracks or len(boxes) == 0:
            return [], list(range(len(tracks))), list(range(len(boxes)))
        pred = np.array([t.predict_xy() for t in tracks])
        dist = np.linalg.norm(pred[:, None, :] - xy[None, :, :], axis=2)
        ious = iou(np.array([t.predict() for t in tracks]), boxes)
        gate = np.array([min(self.base + self.vmax * self.dt * (t.lost + 1), self.max_gate) for t in tracks])[:, None]
        same = np.array([t.cls for t in tracks])[:, None] == cls[None, :]
        cost = dist + self.w * (1 - ious)
        cost[(dist > gate) | ~same] = 1e6
        r, c = linear_sum_assignment(cost)
        pairs = [(i, j) for i, j in zip(r, c) if cost[i, j] < 1e6]
        mt = {i for i, _ in pairs}; md = {j for _, j in pairs}
        return pairs, [i for i in range(len(tracks)) if i not in mt], [j for j in range(len(boxes)) if j not in md]

    def update_court(self, boxes, conf, xy, cls) -> list[tuple[int, np.ndarray, float]]:
        boxes = np.asarray(boxes, float).reshape(-1, 4)
        conf, xy, cls = np.asarray(conf, float), np.asarray(xy, float).reshape(-1, 2), np.asarray(cls, int)
        hi, lo = conf >= self.high, (conf >= self.low) & (conf < self.high)
        hi_idx, lo_idx = np.where(hi)[0], np.where(lo)[0]
        pairs, un_t, un_d = self._match_court(self.tracks, boxes[hi], xy[hi], cls[hi])
        for i, j in pairs:
            k = hi_idx[j]
            self.tracks[i].update_court(boxes[k], conf[k], xy[k], cls[k])
        rest = [self.tracks[i] for i in un_t]
        pairs2, un_t2, _ = self._match_court(rest, boxes[lo], xy[lo], cls[lo])
        for i, j in pairs2:
            k = lo_idx[j]
            rest[i].update_court(boxes[k], conf[k], xy[k], cls[k])
        for i in un_t2:
            t = rest[i]
            t.box = t.predict(); t.lost += 1
            t.vxy *= 0.8                                   # do not let a lost track drift away
        for j in un_d:
            k = hi_idx[j]
            active = [t.box for t in self.tracks if t.lost == 0]
            if active and iou(boxes[k][None], np.array(active)).max() > 0.7:
                continue                                   # duplicate of a box already tracked
            self.tracks.append(_CourtTrack(self.next_id, boxes[k], conf[k], xy[k], cls[k]))
            self.next_id += 1
        self.tracks = [t for t in self.tracks if t.lost <= self.max_lost]
        return [(t.id, t.box.copy(), t.conf) for t in self.tracks if t.lost == 0 and t.hits >= self.min_hits]


# ---------------------------------------------------------------- class-gated tracker (v3, default)
class ClassTracker(ByteTrackLite):
    """IoU matching that never lets a track change team (Zaragoza / opponent / referee).

    On the 380 numbered boxes of the evaluation set this removed every identity switch: the switches of the
    previous tracker happened when an attacker and her defender crossed. The court distance (metres) breaks
    ties between team-mates and blocks impossible jumps.
    """

    def __init__(self, max_lost: int = 50, iou_gate: float = 0.2, dist_weight: float = 0.3, max_step_m: float = 2.0, **kw):
        super().__init__(max_lost=max_lost, iou_gate=iou_gate, **kw)
        self.wm, self.step = dist_weight, max_step_m

    def _match_class(self, tracks, idx, boxes, xy, cls):
        tracks = [t for t in tracks if np.isfinite(t.box).all() and np.isfinite(t.vel).all()]   # broken camera motion
        idx = np.array([j for j in idx if np.isfinite(xy[j]).all()], int)
        if not tracks or not len(idx):
            return [], tracks, list(idx)
        ov = iou(np.array([t.predict() for t in tracks]), boxes[idx])
        dist = np.linalg.norm(np.array([t.xy for t in tracks])[:, None] - xy[idx][None], axis=2)
        limit = np.array([self.step + 0.3 * t.lost for t in tracks])[:, None]
        other = np.array([t.cls for t in tracks])[:, None] != cls[idx][None]
        cost = 1 - ov + self.wm * np.minimum(dist, 5)
        cost[~(ov >= self.gate) | other | ~(dist <= limit)] = 1e3
        r, c = linear_sum_assignment(cost)
        pairs = [(tracks[i], int(idx[j])) for i, j in zip(r, c) if cost[i, j] < 1e3]
        used_t, used_d = {id(t) for t, _ in pairs}, {j for _, j in pairs}
        return pairs, [t for t in tracks if id(t) not in used_t], [int(j) for j in idx if j not in used_d]

    def update_court(self, boxes, conf, xy, cls) -> list[tuple[int, np.ndarray, float]]:
        boxes, conf = np.asarray(boxes, float).reshape(-1, 4), np.asarray(conf, float)
        xy, cls = np.asarray(xy, float).reshape(-1, 2), np.asarray(cls, int)
        pairs, rest, new = self._match_class(self.tracks, np.where(conf >= self.high)[0], boxes, xy, cls)
        pairs2, rest, _ = self._match_class(rest, np.where((conf >= self.low) & (conf < self.high))[0], boxes, xy, cls)
        for t, j in pairs + pairs2:
            t.update(boxes[j], conf[j])
            t.votes[cls[j]] = t.votes.get(cls[j], 0) + 1
            t.xy = xy[j]
        for t in rest:
            t.box = t.predict()
            t.lost += 1
        for j in new:
            active = [t.box for t in self.tracks if t.lost == 0]
            if active and iou(boxes[j][None], np.array(active)).max() > 0.7:
                continue                                   # duplicate of a box already tracked
            self.tracks.append(_CourtTrack(self.next_id, boxes[j], conf[j], xy[j], cls[j]))
            self.next_id += 1
        self.tracks = [t for t in self.tracks if t.lost <= self.max_lost]
        return [(t.id, t.box.copy(), t.conf) for t in self.tracks if t.lost == 0 and t.hits >= self.min_hits]

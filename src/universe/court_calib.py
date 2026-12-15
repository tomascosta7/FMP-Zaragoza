"""Per-frame court calibration refinement on the painted court lines.

Given a first guess of the court -> image homography (from the previous frame and the camera
motion), the white court lines are extracted from the frame and the homography is adjusted so
that the projected FIBA court lines fall on them (distance-transform fit, robust loss). This
removes the drift of the frame-to-frame camera motion.
"""
from __future__ import annotations

import cv2
import numpy as np
from scipy.optimize import least_squares

import fiba_court as fc

SCOREBUG = (230, 590, 1050, 650)


def _dense_lines(step: float = 0.12) -> np.ndarray:
    pts = []
    for pl in fc.court_lines():
        if len(pl) < 2:
            continue
        for a, b in zip(pl[:-1], pl[1:]):
            n = max(2, int(np.hypot(*(b - a)) / step))
            pts.append(np.linspace(a, b, n, endpoint=False))
    return np.vstack(pts)


COURT_PTS = _dense_lines()


def line_mask(frame: np.ndarray, boxes: np.ndarray | None = None) -> np.ndarray:
    """Thin bright low-saturation structures (court paint), players and graphics removed."""
    L = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)[:, :, 0]
    th = cv2.morphologyEx(L, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9)))
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    m = ((th > 18) & (hsv[:, :, 1] < 70) & (hsv[:, :, 2] > 150)).astype(np.uint8) * 255
    x0, y0, x1, y1 = SCOREBUG
    m[y0:y1, x0:x1] = 0
    return m


def occlusion_mask(shape, boxes: np.ndarray | None) -> np.ndarray:
    occ = np.zeros(shape[:2], np.uint8)
    x0, y0, x1, y1 = SCOREBUG
    occ[y0:y1, x0:x1] = 255
    if boxes is not None:
        for b in boxes:
            bx0, by0, bx1, by1 = b[:4].astype(int)
            occ[max(0, by0 - 4):by1 + 4, max(0, bx0 - 4):bx1 + 4] = 255
    return occ


def _correction(p: np.ndarray) -> np.ndarray:
    return np.array([[1 + p[0], p[1], p[2] * 100], [p[3], 1 + p[4], p[5] * 100], [p[6] * 1e-3, p[7] * 1e-3, 1]])


def refine(frame: np.ndarray, H0: np.ndarray, boxes: np.ndarray | None = None,
           clip_px: tuple[float, ...] = (25.0, 8.0)) -> tuple[np.ndarray, dict]:
    """Return (refined court->image homography, info). Falls back to H0 when the fit is poor."""
    h, w = frame.shape[:2]
    mask = line_mask(frame)
    dt = cv2.distanceTransform(255 - mask, cv2.DIST_L2, 5).astype(np.float32)
    occ = occlusion_mask(frame.shape, boxes)

    def visible(H):
        q = fc.project(H, COURT_PTS)
        ok = np.isfinite(q).all(1) & (q[:, 0] >= 1) & (q[:, 0] < w - 1) & (q[:, 1] >= 1) & (q[:, 1] < h - 1)
        idx = np.where(ok)[0]
        qi = q[idx].astype(int)
        keep = occ[qi[:, 1], qi[:, 0]] == 0
        return idx[keep]

    idx = visible(H0)
    if len(idx) < 150:
        return H0, {"ok": False, "reason": "few_visible_points", "visible": int(len(idx))}
    pts = COURT_PTS[idx]

    def score(H, clip):
        q = fc.project(H, pts)
        inside = (q[:, 0] >= 0) & (q[:, 0] < w - 1) & (q[:, 1] >= 0) & (q[:, 1] < h - 1)
        d = np.full(len(q), clip, np.float32)
        qi = q[inside]
        if len(qi) == 0:
            return d
        d[inside] = np.minimum(cv2.remap(dt, qi[:, 0:1].astype(np.float32), qi[:, 1:2].astype(np.float32),
                                         cv2.INTER_LINEAR).ravel(), clip)
        return d

    before = float(np.mean(score(H0, clip_px[-1]) < 3))
    p = np.zeros(8)
    for clip in clip_px:                                  # coarse to fine
        sol = least_squares(lambda x: score(_correction(x) @ H0, clip), p, loss="soft_l1",
                            f_scale=clip / 3, diff_step=1e-3, max_nfev=200)
        p = sol.x
    H = _correction(p) @ H0
    H = H / H[2, 2]
    after = float(np.mean(score(H, clip_px[-1]) < 3))
    # Sanity: the correction must not move the visible court too much and must improve the fit.
    shift = np.median(np.hypot(*(fc.project(H, pts) - fc.project(H0, pts)).T))
    ok = after >= max(before, 0.25) and shift < 60
    return (H if ok else H0), {"ok": bool(ok), "inliers_before": round(before, 3), "inliers_after": round(after, 3),
                               "shift_px": round(float(shift), 1), "visible": int(len(idx))}

"""FIBA court model in metres (x along the length 0-28, y across the width 0-15; y = 0 is the
sideline nearest the main camera) and helpers to draw it in an image or on a 2D minimap."""
from __future__ import annotations

import numpy as np

L, W = 28.0, 15.0
RIM_FROM_BASELINE = 1.575
THREE_R, THREE_CORNER_Y = 6.75, 0.9          # arc radius; corner lines 0.9 m from the sidelines
KEY_W, KEY_L, FT_R = 4.9, 5.8, 1.8
CENTER_R = 1.8


def _arc(cx, cy, r, a0, a1, n=60):
    a = np.linspace(a0, a1, n)
    return np.c_[cx + r * np.cos(a), cy + r * np.sin(a)]


def court_lines() -> list[np.ndarray]:
    """Polylines (N x 2, metres) of the main FIBA court markings."""
    lines = [np.array([[0, 0], [L, 0], [L, W], [0, W], [0, 0]], float),
             np.array([[L / 2, 0], [L / 2, W]], float),
             _arc(L / 2, W / 2, CENTER_R, 0, 2 * np.pi)]
    for side in (0, 1):
        sgn = 1 if side == 0 else -1
        bx = 0.0 if side == 0 else L
        rim_x = bx + sgn * RIM_FROM_BASELINE
        y0, y1 = W / 2 - KEY_W / 2, W / 2 + KEY_W / 2
        ft_x = bx + sgn * KEY_L
        lines.append(np.array([[bx, y0], [ft_x, y0], [ft_x, y1], [bx, y1]], float))
        a = np.arccos(np.clip((W / 2 - THREE_CORNER_Y) / THREE_R, -1, 1))
        # 3-pt arc between the two corner lines (corner points at y = 0.9 and 14.1).
        half = np.pi / 2 - a
        ang = np.linspace(-half, half, 80) if side == 0 else np.linspace(np.pi - half, np.pi + half, 80)
        arc = np.c_[rim_x + THREE_R * np.cos(ang), W / 2 + THREE_R * np.sin(ang)]
        lines.append(np.vstack([[bx, arc[0, 1]], arc, [bx, arc[-1, 1]]]))
        lines.append(_arc(ft_x, W / 2, FT_R, 0, 2 * np.pi))
        lines.append(np.array([[rim_x, W / 2]]))                     # rim (point)
    return lines


def project(H: np.ndarray, pts: np.ndarray) -> np.ndarray:
    p = np.c_[pts, np.ones(len(pts))] @ H.T
    return p[:, :2] / p[:, 2:3]


def draw_on_image(img, H_court_to_img: np.ndarray, color=(0, 255, 255), thickness=1):
    import cv2
    h, w = img.shape[:2]
    for pl in court_lines():
        if len(pl) == 1:
            q = project(H_court_to_img, pl)[0]
            cv2.circle(img, (int(q[0]), int(q[1])), 4, (0, 0, 255), -1, cv2.LINE_AA)
            continue
        dense = np.vstack([np.linspace(pl[i], pl[i + 1], 20) for i in range(len(pl) - 1)])
        q = project(H_court_to_img, dense)
        ok = np.isfinite(q).all(1) & (np.abs(q) < 5 * max(w, h)).all(1)
        cv2.polylines(img, [q[ok].astype(np.int32)], False, color, thickness, cv2.LINE_AA)
    return img


def minimap(scale: float = 20.0, margin: int = 20):
    """Blank top-down court image and a function court(m) -> pixel."""
    import cv2
    w, h = int(L * scale) + 2 * margin, int(W * scale) + 2 * margin
    img = np.full((h, w, 3), (205, 225, 238), np.uint8)
    def to_px(xy):
        xy = np.atleast_2d(xy)
        return np.c_[margin + xy[:, 0] * scale, margin + (W - xy[:, 1]) * scale]
    for pl in court_lines():
        if len(pl) == 1:
            q = to_px(pl)[0]
            cv2.circle(img, (int(q[0]), int(q[1])), 3, (40, 40, 200), -1, cv2.LINE_AA)
        else:
            cv2.polylines(img, [to_px(pl).astype(np.int32)], False, (90, 90, 90), 1, cv2.LINE_AA)
    return img, to_px

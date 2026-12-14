"""FIBA half court drawn in metres (basket at the bottom).

Axes: horizontal = court width (0-15 m), vertical = distance from the baseline (0-14 m).
"""
import numpy as np
from matplotlib.patches import Arc, Circle, Rectangle

WIDTH, HALF = 15.0, 14.0
BASKET = (7.5, 1.575)          # (width, length) position of the rim centre
THREE_R, CORNER_X = 6.75, 0.9  # 3-pt radius, corner line distance from the sideline
CORNER_LEN = BASKET[1] + np.sqrt(THREE_R**2 - (BASKET[0] - CORNER_X) ** 2)  # ~2.99 m
LINE = dict(color="#B0B4BA", lw=1.2, fill=False)


def draw_half_court(ax, color="#B0B4BA"):
    lw = dict(color=color, lw=1.2, fill=False)
    ax.add_patch(Rectangle((0, 0), WIDTH, HALF, **lw))                       # half court
    ax.add_patch(Rectangle((BASKET[0] - 2.45, 0), 4.9, 5.8, **lw))           # paint
    ax.add_patch(Arc((BASKET[0], 5.8), 3.6, 3.6, theta1=0, theta2=180, color=color, lw=1.2))  # FT circle
    ax.add_patch(Circle(BASKET, 0.225, **lw))                                # rim
    ax.plot([BASKET[0] - 0.9, BASKET[0] + 0.9], [1.2, 1.2], color=color, lw=2)  # backboard
    ax.add_patch(Arc(BASKET, 2.5, 2.5, theta1=0, theta2=180, color=color, lw=1.2))  # restricted area
    # three-point line: corners + arc
    ax.plot([CORNER_X, CORNER_X], [0, CORNER_LEN], color=color, lw=1.2)
    ax.plot([WIDTH - CORNER_X, WIDTH - CORNER_X], [0, CORNER_LEN], color=color, lw=1.2)
    ang = np.degrees(np.arcsin((CORNER_LEN - BASKET[1]) / THREE_R))
    ax.add_patch(Arc(BASKET, 2 * THREE_R, 2 * THREE_R, theta1=ang, theta2=180 - ang, color=color, lw=1.2))
    ax.add_patch(Arc((BASKET[0], HALF), 3.6, 3.6, theta1=180, theta2=360, color=color, lw=1.2))  # centre circle
    ax.set_xlim(-0.3, WIDTH + 0.3)
    ax.set_ylim(-0.3, HALF + 0.3)
    ax.set_aspect("equal")
    ax.axis("off")
    return ax


def plotly_court_shapes(color: str = "#9CA3AF", width: float = 1.4) -> list[dict]:
    """Same half court as draw_half_court, as Plotly layout shapes (x = width, y = from baseline)."""
    line = dict(color=color, width=width)

    def arc(cx, cy, r, a0, a1, n=60):
        t = np.radians(np.linspace(a0, a1, n))
        pts = [f"{cx + r * np.cos(a):.3f},{cy + r * np.sin(a):.3f}" for a in t]
        return dict(type="path", path="M " + " L ".join(pts), line=line, layer="below")

    ang = np.degrees(np.arcsin((CORNER_LEN - BASKET[1]) / THREE_R))
    return [
        dict(type="rect", x0=0, y0=0, x1=WIDTH, y1=HALF, line=line, layer="below"),
        dict(type="rect", x0=BASKET[0] - 2.45, y0=0, x1=BASKET[0] + 2.45, y1=5.8, line=line, layer="below"),
        arc(BASKET[0], 5.8, 1.8, 0, 180),
        dict(type="circle", x0=BASKET[0] - .225, y0=BASKET[1] - .225, x1=BASKET[0] + .225, y1=BASKET[1] + .225,
             line=line, layer="below"),
        dict(type="line", x0=BASKET[0] - .9, y0=1.2, x1=BASKET[0] + .9, y1=1.2, line=dict(color=color, width=3)),
        arc(BASKET[0], BASKET[1], 1.25, 0, 180),
        dict(type="line", x0=CORNER_X, y0=0, x1=CORNER_X, y1=CORNER_LEN, line=line, layer="below"),
        dict(type="line", x0=WIDTH - CORNER_X, y0=0, x1=WIDTH - CORNER_X, y1=CORNER_LEN, line=line, layer="below"),
        arc(BASKET[0], BASKET[1], THREE_R, ang, 180 - ang),
        arc(BASKET[0], HALF, 1.8, 180, 360),
    ]

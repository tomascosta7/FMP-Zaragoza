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

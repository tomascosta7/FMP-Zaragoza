"""Name tracks by what each player looks like (hair, skin, sleeves, shoes, shirt), learned from named tracks.

1. Features: colour histograms of 8 body bands + a coarse shape descriptor (HOG), on boxes that nobody covers.
2. A small softmax classifier per team, trained on the tracks already named (evaluation labels, Review screen).
3. All tracks of a team are named together (integer programme): one player cannot be in two places at once nor
   run faster than ~7 m/s between two tracks, and only players of the official lineup are candidates.
Tracks without enough evidence stay unnamed: they are for the Review screen. Needs only numpy, scipy and OpenCV.
Works best when every player has named tracks spread over the quarter: names learned from one minute only are much
less reliable ten minutes later.
"""
from __future__ import annotations

import cv2
import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp, minimize
from scipy.sparse import lil_matrix

BANDS = ((0, 14), (10, 22), (20, 40), (36, 52), (50, 66), (64, 82), (80, 100), (96, 112))


def _shape(gray: np.ndarray) -> np.ndarray:
    """Coarse HOG (8 px cells, 9 orientations, 16 px blocks); written here because OpenCV 5 has no HOGDescriptor."""
    g = gray.astype(np.float32)
    gx, gy = cv2.filter2D(g, -1, np.array([[-1, 0, 1]], np.float32)), cv2.filter2D(g, -1, np.array([[-1], [0], [1]], np.float32))
    mag, ang = np.hypot(gx, gy), np.mod(np.arctan2(gy, gx), np.pi)
    H, W = gray.shape[0] // 8, gray.shape[1] // 8
    r, c = np.indices(gray.shape)
    k = (r // 8 * W + c // 8) * 9 + np.minimum((ang / np.pi * 9).astype(int), 8)
    h = np.bincount(k.ravel(), mag.ravel(), H * W * 9).reshape(H, W, 9)
    b = h[:H // 2 * 2, :W // 2 * 2].reshape(H // 2, 2, W // 2, 2, 9).transpose(0, 2, 1, 3, 4).reshape(-1, 36)
    b = np.minimum(b / (np.linalg.norm(b, axis=1, keepdims=True) + 1e-3), 0.2)
    return (b / (np.linalg.norm(b, axis=1, keepdims=True) + 1e-3)).ravel()


def feature(crop: np.ndarray) -> np.ndarray:
    c = cv2.resize(crop, (48, 112))
    lab = cv2.cvtColor(c, cv2.COLOR_BGR2LAB)[:, 10:38]
    v = []
    for a, b in BANDS:
        p = lab[a:b].reshape(-1, 3).astype(np.float32)
        for ch, (lo, hi, n) in enumerate(((0, 256, 8), (110, 160, 6), (100, 180, 8))):
            h = np.histogram(np.clip(p[:, ch], lo, hi - 1), n, (lo, hi))[0]
            v.append(np.sqrt(h / h.sum()))
    return np.concatenate(v + [_shape(cv2.cvtColor(c, cv2.COLOR_BGR2GRAY)) * 0.6]).astype(np.float32)


def crop_features(video, boxes: pd.DataFrame, every: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """Features of the clear boxes of every `every`-th frame. Returns (track ids, features)."""
    by = {int(f): g[["track_id", "x0", "y0", "x1", "y1"]].to_numpy() for f, g in boxes.groupby("frame_index")
          if int(f) % every == 0}
    todo = sorted(by)
    cap, pos, ids, X = cv2.VideoCapture(str(video)), None, [], []
    for n, f in enumerate(todo):
        if pos is None or not 0 <= f - pos <= 250:
            cap.set(cv2.CAP_PROP_POS_FRAMES, f)
        else:
            for _ in range(f - pos):
                cap.grab()
        ok, img = cap.read()
        pos = f + 1
        if not ok:
            pos = None
            continue
        b = by[f]
        for i, (t, x0, y0, x1, y1) in enumerate(b):
            iw = np.clip(np.minimum(x1, b[:, 3]) - np.maximum(x0, b[:, 1]), 0, None)
            ih = np.clip(np.minimum(y1, b[:, 4]) - np.maximum(y0, b[:, 2]), 0, None)
            inter = iw * ih
            ov = inter / ((x1 - x0) * (y1 - y0) + (b[:, 3] - b[:, 1]) * (b[:, 4] - b[:, 2]) - inter)
            ov[i] = 0
            if ov.max() < 0.15 and x0 > 2 and x1 < img.shape[1] - 2 and y1 < 590 and y1 - y0 > 70:
                ids.append(int(t))
                X.append(feature(img[max(int(y0), 0):int(y1), int(x0):int(x1)]))
        if n % 100 == 0:
            print(f"PROGRESS looks {n}/{len(todo)}", flush=True)
    return np.array(ids, int), (np.array(X) if X else np.zeros((0, 932), np.float32))


def _fit(X, y, K, l2=20.0, dims=60):
    """Standardise -> PCA -> balanced softmax regression. Returns a function X -> probabilities."""
    mu, sd = X.mean(0), X.std(0) + 1e-6
    Z = (X - mu) / sd
    V = np.linalg.svd(Z - Z.mean(0), full_matrices=False)[2][:min(dims, len(X) - 1)]
    Z = np.c_[Z @ V.T, np.ones(len(X))]
    w = (len(y) / (K * np.bincount(y, minlength=K).clip(1)))[y]
    Y = np.eye(K)[y]

    def loss(p):
        W = p.reshape(-1, K)
        s = Z @ W
        s -= s.max(1, keepdims=True)
        P = np.exp(s)
        P /= P.sum(1, keepdims=True)
        reg = W.copy()
        reg[-1] = 0
        return -(w * np.log((P * Y).sum(1) + 1e-12)).sum() + l2 / 2 * (reg ** 2).sum(), \
            (Z.T @ ((P - Y) * w[:, None]) + l2 * reg).ravel()

    W = minimize(loss, np.zeros(Z.shape[1] * K), jac=True, method="L-BFGS-B", options={"maxiter": 500}).x.reshape(-1, K)

    def prob(Q):
        s = np.c_[((Q - mu) / sd) @ V.T, np.ones(len(Q))] @ W
        s -= s.max(1, keepdims=True)
        P = np.exp(s)
        return P / P.sum(1, keepdims=True)
    return prob


def name_tracks(tr: pd.DataFrame, ids: np.ndarray, X: np.ndarray, known: dict[int, int],
                candidates: dict[int, list[int]], window_s: float = 40.0) -> dict[int, int]:
    """tr: one row per track (index track_id; team_id, t0, t1 in s, x0, y0, x1, y1). Returns the new names."""
    out: dict[int, int] = {}
    for team, I in tr.groupby("team_id"):
        I = I.sort_values("t0")
        kn = {t: p for t, p in known.items() if t in I.index}
        cl = sorted(set(kn.values()))
        use = np.isin(ids, list(kn))
        if len(cl) < 2 or use.sum() < 50:
            continue
        col = {p: k for k, p in enumerate(cl)}
        K = len(cl)
        prob = _fit(X[use], np.array([col[kn[t]] for t in ids[use]]), K)
        score = {}
        for t in I.index:
            s = np.full(K, -50.0)
            if t in kn:
                s[col[kn[t]]] = 50
            elif (q := ids == t).any():
                LP = np.log(np.clip(prob(X[q]), 0.02, 1)).mean(0)
                ok = np.array([p in candidates.get(t, []) for p in cl])
                if ok.any():
                    P = np.where(ok, np.exp(LP), 0)
                    s = np.where(ok, (LP - np.log(1 / K)) * np.sqrt(q.sum()), -50.0)
                    # Stricter when somebody on court has no named track yet (she would be taken for another player).
                    # 0.4: on a quarter of the tracks named by hand, hidden from the model, 71 % named and 96 % of them right (Q1).
                    unknown = any(p not in cl for p in candidates.get(t, []))
                    if P.max() / P.sum() < (0.8 if unknown else 0.4):
                        s = np.full(K, -50.0)
            else:
                s = np.where([p in candidates.get(t, []) for p in cl], 0.0, -50.0)
            score[t] = s
        fixed = dict(kn)
        t_start = I["t0"].min()
        while t_start <= I["t0"].max():
            T = list(I.index[(I["t0"] >= t_start) & (I["t0"] < t_start + window_s)])
            t_start += window_s
            if not T:
                continue
            lo, hi = I.loc[T, "t0"].min() - 4, I.loc[T, "t1"].max() + 4
            T += [t for t in fixed if t not in T and I.at[t, "t1"] >= lo and I.at[t, "t0"] <= hi]    # already named
            S = np.array([np.where(np.arange(K) == col[fixed[t]], 50.0, -50.0) if t in fixed else score[t] for t in T])
            J, N = I.loc[T], len(T)
            bad, link = [], []
            for i in range(N):
                for j in range(N):
                    if i == j or (J.t0.iloc[i], i) > (J.t0.iloc[j], j):
                        continue
                    gap = J.t0.iloc[j] - J.t1.iloc[i]
                    if gap > 4:
                        continue
                    if gap <= 0:
                        bad.append((i, j))
                        continue
                    d = float(np.hypot(J.x0.iloc[j] - J.x1.iloc[i], J.y0.iloc[j] - J.y1.iloc[i]))
                    if d > 2.5 + 7 * gap:
                        bad.append((i, j))
                    elif gap <= 1.5 and d + gap < 3:
                        link.append((i, j, 3 - d - gap))   # ends and starts close by: probably the same player
            bad = [(i, j) for i, j in bad if not (T[i] in fixed and T[j] in fixed)]
            nv = (N + len(link)) * K
            cost = np.zeros(nv)
            cost[:N * K] = -(S - 0.5).ravel()
            A, u, q = lil_matrix((N + (len(bad) + 2 * len(link)) * K, nv)), [], 0
            for i in range(N):
                A[q, i * K:i * K + K] = 1
                u.append(1)
                q += 1
            for i, j in bad:
                for k in range(K):
                    A[q, i * K + k] = A[q, j * K + k] = 1
                    u.append(1)
                    q += 1
            for z, (i, j, b) in enumerate(link):
                for k in range(K):
                    v = (N + z) * K + k
                    cost[v] = -b
                    for m in (i, j):
                        A[q, v], A[q, m * K + k] = 1, -1
                        u.append(0)
                        q += 1
            r = milp(cost, constraints=LinearConstraint(A.tocsr(), -np.inf, u), integrality=np.ones(nv),
                     bounds=Bounds(0, 1), options={"time_limit": 20})
            if r.x is None:
                continue
            x = r.x[:N * K].reshape(N, K)
            for i, t in enumerate(T):
                if t not in fixed and x[i].max() > 0.5:
                    fixed[t] = out[t] = cl[int(x[i].argmax())]
    return out

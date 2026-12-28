"""Prototype tracker for a broadcast clip (Zaragoza Tracking Studio, step 1).

Stage 1  detect : YOLO (ONNX) person + ball detection and camera motion (ORB + RANSAC homography
                  between consecutive frames, players and graphics masked). Resumable by frame range.
Stage 2  track  : court calibration propagated through the camera motion, players kept only if their
                  feet are on the court, ByteTrack ids, team by jersey colour (k-means, voted per track),
                  positions in metres, CSV + annotated video (broadcast + 2D court).

Runs with onnxruntime only (no PyTorch). On a Mac it uses the CoreML provider (Apple GPU / Neural
Engine) when available, otherwise the CPU.

Usage:
    python src/universe/track_clip.py detect --clip clip.mp4 --out OUT [--start 0 --end 750] [--step 2]
    python src/universe/track_clip.py track  --clip clip.mp4 --out OUT --h0 H0.npy
"""
from __future__ import annotations

import argparse
import os
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import court_calib  # noqa: E402
import fiba_court as fc  # noqa: E402

# Unified detection classes used everywhere after the detector:
#   0 zaragoza, 1 opponent, 2 referee, 3 ball, 9 person (team unknown: generic COCO model)
ZGZ, OPP, REF, BALL, PERSON = 0, 1, 2, 3, 9
PEOPLE = [ZGZ, OPP, REF, PERSON]
COCO_PERSON, COCO_BALL = 0, 32
# Broadcast graphics that do not move with the camera (Siroko TV 720p): scorebug strip.
STATIC_MASKS = [(230, 590, 1050, 650)]


# ----------------------------------------------------------------------------- detection
class Detector:
    def __init__(self, model: Path, threads: int = 0):
        import onnxruntime as ort
        so = ort.SessionOptions()
        if threads:
            so.intra_op_num_threads = threads
        prov = [p for p in ("CoreMLExecutionProvider", "CUDAExecutionProvider", "CPUExecutionProvider")
                if p in ort.get_available_providers()]
        self.sess = ort.InferenceSession(str(model), so, providers=prov)
        self.inp = self.sess.get_inputs()[0].name
        self.provider = self.sess.get_providers()[0]
        shape = self.sess.get_inputs()[0].shape                # [1, 3, H, W]
        self.in_h, self.in_w = int(shape[2]), int(shape[3])
        n_out = self.sess.get_outputs()[0].shape[1]           # 4 + number of classes
        self.scheme = "coco" if n_out == 84 else "zgz"

    def __call__(self, frame: np.ndarray, conf: float = 0.25) -> np.ndarray:
        h, w = frame.shape[:2]
        ih, iw = self.in_h, self.in_w                     # model input (e.g. 736 x 1280 or 1280 x 1280)
        r = min(ih / h, iw / w)
        nh, nw = int(round(h * r)), int(round(w * r))
        canvas = np.full((ih, iw, 3), 114, np.uint8)
        top, left = (ih - nh) // 2, (iw - nw) // 2
        canvas[top:top + nh, left:left + nw] = frame if (nh, nw) == (h, w) else cv2.resize(frame, (nw, nh))
        x = canvas[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        out = self.sess.run(None, {self.inp: x})[0][0].T            # (8400, 84): cx cy w h + 80 scores
        cls = out[:, 4:].argmax(1)
        score = out[np.arange(len(out)), 4 + cls]
        if self.scheme == "coco":                         # generic model: person / sports ball
            keep = (score > conf) & np.isin(cls, [COCO_PERSON, COCO_BALL])
            cls = np.where(cls == COCO_BALL, BALL, PERSON)
        else:                                             # our model: zaragoza / opponent / referee / ball
            keep = score > conf
        b, cls, score = out[keep, :4], cls[keep], score[keep]
        xyxy = np.c_[b[:, 0] - b[:, 2] / 2, b[:, 1] - b[:, 3] / 2, b[:, 0] + b[:, 2] / 2, b[:, 1] + b[:, 3] / 2]
        xyxy[:, [0, 2]] = (xyxy[:, [0, 2]] - left) / r
        xyxy[:, [1, 3]] = (xyxy[:, [1, 3]] - top) / r
        res = []
        # NMS across all people classes together (one box per person), the ball on its own.
        groups = [np.isin(cls, PEOPLE), cls == BALL]
        for m in groups:
            if not m.any():
                continue
            xywh = np.c_[xyxy[m][:, :2], xyxy[m][:, 2:] - xyxy[m][:, :2]]   # NMSBoxes expects x, y, w, h
            idx = np.array(cv2.dnn.NMSBoxes(xywh.tolist(), score[m].tolist(), conf, 0.5)).reshape(-1)
            res.append(np.c_[xyxy[m][idx], score[m][idx], cls[m][idx]])
        return np.vstack(res) if res else np.zeros((0, 6))


def motion_mask(shape, boxes: np.ndarray) -> np.ndarray:
    m = np.full(shape[:2], 255, np.uint8)
    for x0, y0, x1, y1 in STATIC_MASKS:
        m[y0:y1, x0:x1] = 0
    for b in boxes:
        x0, y0, x1, y1 = b[:4].astype(int)
        m[max(0, y0 - 5):y1 + 5, max(0, x0 - 5):x1 + 5] = 0
    return m


def camera_motion(orb, prev, cur, mprev, mcur):
    """Homography mapping previous-frame pixels to current-frame pixels (None if unreliable)."""
    k1, d1 = orb.detectAndCompute(prev, mprev)
    k2, d2 = orb.detectAndCompute(cur, mcur)
    if d1 is None or d2 is None or len(k1) < 30 or len(k2) < 30:
        return None, 0
    matches = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(d1, d2)
    if len(matches) < 30:
        return None, 0
    p1 = np.float32([k1[m.queryIdx].pt for m in matches])
    p2 = np.float32([k2[m.trainIdx].pt for m in matches])
    M, inl = cv2.findHomography(p1, p2, cv2.RANSAC, 2.0)
    n = int(inl.sum()) if inl is not None else 0
    return (M if n >= 40 else None), n


def detect(clip: Path, out: Path, model: Path, start: int, end: int | None, step: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    det = Detector(model)
    cap = cv2.VideoCapture(str(clip))
    fps = cap.get(cv2.CAP_PROP_FPS)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    end = min(end or n, n)
    orb = cv2.ORB_create(1500)
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, start - step))
    prev_gray = prev_mask = None
    if start > 0:   # previous processed frame for the motion chain
        ok, f = cap.read()
        if ok:
            pb = det(f)
            prev_gray, prev_mask = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), motion_mask(f.shape, pb[np.isin(pb[:, 5], PEOPLE)])
        cap.set(cv2.CAP_PROP_POS_FRAMES, start)
    rows, motion = [], []
    for fi in range(start, end):
        ok, frame = cap.read()
        if not ok:
            break
        if (fi - start) % step:
            continue
        if (fi - start) % 250 == 0:
            print(f"PROGRESS detect {fi - start}/{end - start}", flush=True)
        boxes = det(frame)
        for b in boxes:
            rows.append({"frame": fi, "x0": b[0], "y0": b[1], "x1": b[2], "y1": b[3], "conf": b[4], "cls": int(b[5])})
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        mask = motion_mask(frame.shape, boxes[np.isin(boxes[:, 5], PEOPLE)])
        if prev_gray is not None:
            M, ninl = camera_motion(orb, prev_gray, gray, prev_mask, mask)
            motion.append({"frame": fi, "ok": M is not None, "inliers": ninl,
                           "M": json.dumps(M.tolist()) if M is not None else None})
        prev_gray, prev_mask = gray, mask
    tag = f"{start:06d}_{end:06d}"
    pd.DataFrame(rows).to_parquet(out / f"det_{tag}.parquet", index=False)
    pd.DataFrame(motion).to_parquet(out / f"motion_{tag}.parquet", index=False)
    (out / "clip_info.json").write_text(json.dumps({"fps": fps, "frames": n, "step": step,
                                                   "provider": det.provider,
                                                   "scheme": det.scheme}), encoding="utf-8")
    print(f"frames {start}-{end}: {len(rows)} detections, provider {det.provider}")


def iter_frames(cap, frames):
    """Yield (frame_index, image) for the sorted frame list, reading the video sequentially
    (one seek at the start; much faster than seeking every frame in a long video)."""
    if not frames:
        return
    wanted = set(frames)
    cap.set(cv2.CAP_PROP_POS_FRAMES, frames[0])
    fi, last = frames[0], frames[-1]
    while fi <= last:
        if fi in wanted:
            ok, img = cap.read()
            if not ok:
                return
            yield fi, img
        elif not cap.grab():
            return
        fi += 1


def load_detections(out: Path) -> pd.DataFrame:
    det = pd.concat([pd.read_parquet(f) for f in sorted(out.glob("det_*.parquet"))])
    info = json.loads((out / "clip_info.json").read_text()) if (out / "clip_info.json").exists() else {}
    if "scheme" not in info:                              # runs made before the unified classes
        det["cls"] = det["cls"].map({COCO_PERSON: PERSON, COCO_BALL: BALL}).fillna(PERSON).astype(int)
    return det


# ----------------------------------------------------------------------------- calibration
def floor_mask(shape, H_court_to_img: np.ndarray, margin: float = 0.5) -> np.ndarray:
    """Pixels on the court floor (the floor is planar, so its motion is an exact homography;
    crowd, benches and LED boards are excluded because they move or change on their own)."""
    corners = np.array([[-margin, -margin], [28 + margin, -margin], [28 + margin, 15 + margin], [-margin, 15 + margin]])
    q = fc.project(H_court_to_img, corners)
    m = np.zeros(shape[:2], np.uint8)
    if np.isfinite(q).all():
        cv2.fillPoly(m, [q.astype(np.int32)], 255)
    return m


RESCUE_FIT = 0.55            # share of visible court-line points within 3 px of paint; below it, try a rescue


def _match_pair(bf, k1, d1, k2, d2):
    """Homography between two sets of ORB features (None if unreliable) and its inliers."""
    if d1 is None or d2 is None or len(k1) < 50 or len(k2) < 50:
        return None, 0
    ms = [p[0] for p in bf.knnMatch(d1, d2, k=2) if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
    if len(ms) < 30:
        return None, len(ms)
    M, inl = cv2.findHomography(np.float32([k1[m.queryIdx].pt for m in ms]), np.float32([k2[m.trainIdx].pt for m in ms]),
                                cv2.RANSAC, 2.0)
    n = int(inl.sum()) if inl is not None else 0
    return (M if M is not None and n >= 30 else None), n


def calibrate(clip: Path, out: Path, h0_path: Path | None = None, refine_lines: bool = True,
              seeds: list[tuple[int, np.ndarray]] | None = None) -> None:
    """Court homography per processed frame: match each frame to a reference keyframe on the floor
    only; when the overlap gets too small the current frame becomes the new reference."""
    info = json.loads((out / "clip_info.json").read_text())
    det = load_detections(out)
    frames = sorted(det["frame"].unique())
    cap = cv2.VideoCapture(str(clip))
    orb = cv2.ORB_create(3000)
    bf = cv2.BFMatcher(cv2.NORM_HAMMING)
    seeds = sorted(seeds or [], key=lambda s: s[0])
    if h0_path is not None:
        seeds = [(frames[0], np.load(h0_path))] + seeds
    if not seeds:
        raise SystemExit("calibrate needs --h0 or --seeds (at least one manually calibrated frame)")
    seed_at = {f: H for f, H in seeds}
    # Start from the last seed at or before the first frame (else the first seed).
    before = [s for s in seeds if s[0] <= frames[0]]
    H = (before[-1] if before else seeds[0])[1].copy()
    ref = prev = None
    bank: list[dict] = []
    for sf, sH in seeds:                                  # seeds also go into the re-localisation bank
        cap.set(cv2.CAP_PROP_POS_FRAMES, sf)
        ok, simg = cap.read()
        if ok:
            sg = cv2.cvtColor(simg, cv2.COLOR_BGR2GRAY)
            sk, sd = orb.detectAndCompute(sg, cv2.bitwise_and(motion_mask(simg.shape, np.zeros((0, 4))),
                                                              floor_mask(simg.shape, sH)))
            bank.append({"k": sk, "d": sd, "H": sH.copy(), "frame": sf})
    rows, n_seeds, last_try = [], len(bank), -99
    for fi, frame in iter_frames(cap, frames):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        boxes = det[(det["frame"] == fi) & (det["cls"].isin(PEOPLE))][["x0", "y0", "x1", "y1"]].to_numpy()
        mask = cv2.bitwise_and(motion_mask(frame.shape, boxes), floor_mask(frame.shape, H))
        if (rows and rows[-1]["status"] == "lost") or cv2.countNonZero(mask) < 0.15 * mask.size:
            mask = motion_mask(frame.shape, boxes)        # calibration unsure: use the whole frame
        k, d = orb.detectAndCompute(gray, mask)
        status, n = "ref", 0
        if fi in seed_at:                                 # a manually calibrated frame wins
            H, ref = seed_at[fi].copy(), None

        def match(src):
            if src is None or src["d"] is None or d is None or len(k) < 50:
                return None, 0
            ms = [m for m, m2 in (p for p in bf.knnMatch(src["d"], d, k=2) if len(p) == 2)
                  if m.distance < 0.75 * m2.distance]
            if len(ms) < 30:
                return None, len(ms)
            p1 = np.float32([src["k"][m.queryIdx].pt for m in ms])
            p2 = np.float32([k[m.trainIdx].pt for m in ms])
            M, inl = cv2.findHomography(p1, p2, cv2.RANSAC, 2.0)
            nn = int(inl.sum()) if inl is not None else 0
            return (M if M is not None and nn >= 30 else None), nn

        if ref is not None and fi not in seed_at:
            M, n = match(ref)                             # 1) against the reference keyframe
            if M is not None:
                H, status = M @ ref["H"], "matched"
            else:
                M, n = match(prev)                        # 2) against the previous frame (chain)
                if M is not None:
                    H, status = M @ prev["H"], "chained"
                else:
                    # 3) re-localise against a bank of well-calibrated keyframes (the camera keeps
                    #    returning to similar views, e.g. the same basket).
                    best = (None, 0, None)
                    for kf in reversed(bank[:n_seeds] + bank[n_seeds:][-40:]):   # seeds never drop out
                        Mk, nk = match(kf)
                        if Mk is not None and nk > best[1]:
                            best = (Mk, nk, kf)
                    if best[0] is not None:
                        H, n, status = best[0] @ best[2]["H"], best[1], "relocalised"
                    else:
                        status = "lost"                   # camera cut / blur: keep the last H
        H = H / H[2, 2]
        info = {"ok": False}
        if len(rows) % 250 == 0:
            print(f"PROGRESS calibrate {len(rows)}/{len(frames)}", flush=True)
        if refine_lines:                                  # snap the court lines onto the painted lines
            H, info = court_calib.refine(frame, H, boxes)
            fit = info.get("inliers_after", 0.0)
            # Rescue: after a pan the lines can snap onto the wrong paint (it looks "refined" but the fit is
            # poor). Restart from the best matching seed / good keyframe and keep it only if it fits better.
            if fit < RESCUE_FIT and bank and len(rows) - last_try >= 5:
                last_try, best = len(rows), (None, 0)
                kw, dw = orb.detectAndCompute(gray, motion_mask(frame.shape, boxes))
                for kf in bank[:n_seeds] + bank[n_seeds:][-20:]:
                    Mk, nk = _match_pair(bf, kf["k"], kf["d"], kw, dw)
                    if Mk is not None and nk > best[1]:
                        best = (Mk @ kf["H"], nk)
                if best[0] is not None:
                    Hr, ir = court_calib.refine(frame, best[0] / best[0][2, 2], boxes)
                    if ir.get("ok") and ir["inliers_after"] > fit + 0.05:
                        H, info, status, n = Hr, ir, "rescued", best[1]
        rows.append({"frame": fi, "status": status, "inliers": n, "refined": info.get("ok", False),
                     "line_fit": info.get("inliers_after", np.nan), "H": json.dumps(H.tolist())})
        cur = {"k": k, "d": d, "H": H.copy()}
        if info.get("ok") and info.get("inliers_after", 0) >= 0.5 and (not bank or fi - bank[-1]["frame"] >= 25):
            bank.append({**cur, "frame": fi})
        if ref is None or status in ("chained", "relocalised", "rescued") or (status == "matched" and n < 150):
            ref = cur
        prev = cur
    pd.DataFrame(rows).to_parquet(out / "calibration.parquet", index=False)
    r = pd.DataFrame(rows)
    print("calibration:", r["status"].value_counts().to_dict(), "| refined on lines:",
          f"{r['refined'].mean():.0%}", "| median line fit:", round(float(r["line_fit"].median()), 3))


# ----------------------------------------------------------------------------- tracking
def torso_colour(frame, b) -> np.ndarray:
    x0, y0, x1, y1 = b
    h, w = y1 - y0, x1 - x0
    crop = frame[int(y0 + 0.18 * h):int(y0 + 0.5 * h), int(x0 + 0.25 * w):int(x1 - 0.25 * w)]
    if crop.size == 0:
        return np.full(3, np.nan)
    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(float)
    return np.median(lab, axis=0)


def track(clip: Path, out: Path, h0_path: Path, render: bool = True) -> None:
    from simple_tracker import ByteTrackLite, ClassTracker, CourtTracker, iou
    info = json.loads((out / "clip_info.json").read_text())
    fps, step = info["fps"], info["step"]
    det = load_detections(out).sort_values("frame")
    mot = pd.concat([pd.read_parquet(f) for f in sorted(out.glob("motion_*.parquet"))]).set_index("frame")
    frames = sorted(det["frame"].unique())

    # Court -> image homography for every processed frame.
    Hs, calib_ok = {}, {}
    cal_path = out / "calibration.parquet"
    lost_view = {}
    if cal_path.exists():
        cal = pd.read_parquet(cal_path).set_index("frame")
        for fi in frames:
            Hs[fi] = np.array(json.loads(cal.at[fi, "H"]))
            calib_ok[fi] = bool(cal.at[fi, "status"] != "lost" or cal.at[fi, "refined"])
            lost_view[fi] = cal.at[fi, "status"] == "lost"
    else:                                             # fallback: chain of frame-to-frame motions
        H = np.load(h0_path)
        for fi in frames:
            if fi in mot.index and mot.at[fi, "ok"]:
                H = np.array(json.loads(mot.at[fi, "M"])) @ H
                calib_ok[fi] = True
            else:
                calib_ok[fi] = fi == frames[0]
            Hs[fi] = H / H[2, 2]

    cap = cv2.VideoCapture(str(clip))
    use_court = os.environ.get("ZGZ_TRACKER", "class") == "court" and det["cls"].isin([ZGZ, OPP, REF]).any()
    tracker = (CourtTracker(dt=step / fps, max_lost=int(float(os.environ.get("ZGZ_MAXLOST_S", 3)) * fps / step),
                            max_gate_m=float(os.environ.get("ZGZ_MAXGATE_M", 8)),
                            iou_weight=float(os.environ.get("ZGZ_IOUW", 1))) if use_court
               else ByteTrackLite(max_lost=int(2 * fps / step)))
    # Default with our trained detector: a track never changes team (ZGZ_TRACKER=bytetrack = previous behaviour).
    use_class = os.environ.get("ZGZ_TRACKER", "class") == "class" and det["cls"].isin([ZGZ, OPP, REF]).any()
    if use_class:
        tracker = ClassTracker(max_lost=int(2 * fps / step))
    off_streak, cuts = 0, 0
    recs, frame_cache = [], {}
    for fi, frame in iter_frames(cap, frames):
        d = det[(det["frame"] == fi) & (det["cls"].isin(PEOPLE))]
        if use_court:
            # Camera cut (close-up, replay, graphics): court lost or almost nobody on screen. Identities are not
            # carried across a cut longer than ~0.5 s: positions after it are not continuous.
            if lost_view.get(fi, False) or len(d) < 3:
                off_streak += 1
                if off_streak == max(2, int(0.5 * fps / step)):
                    tracker.tracks, cuts = [], cuts + 1
                d = d.iloc[0:0]                            # no people this frame; the ball is still recorded
            else:
                off_streak = 0
        Hinv = np.linalg.inv(Hs[fi])
        feet = np.c_[((d["x0"] + d["x1"]) / 2).to_numpy(), d["y1"].to_numpy()]
        court = fc.project(Hinv, feet) if len(feet) else np.zeros((0, 2))
        # Keep people on the court. With our trained detector (classes known, crowd not detected) the margin is
        # wider: players inbounding from outside the lines (2 m) and referees, who work off the court (6 m).
        trained = det["cls"].isin([ZGZ, OPP, REF]).any()
        m = np.where(d["cls"].to_numpy() == REF, 6.0, 2.0) if trained else np.full(len(d), 0.5)
        on = ((court[:, 0] > -m) & (court[:, 0] < 28 + m) & (court[:, 1] > -m) & (court[:, 1] < 15 + m)) \
            if len(court) else np.zeros(0, bool)
        d, court = d[on], court[on]
        M = np.array(json.loads(mot.at[fi, "M"])) if fi in mot.index and mot.at[fi, "ok"] else None
        tracker.apply_camera(M)
        dboxes = d[["x0", "y0", "x1", "y1"]].to_numpy()
        dcls = d["cls"].to_numpy()
        upd = (tracker.update_court(dboxes, d["conf"].to_numpy(), court, dcls) if use_court or use_class
               else tracker.update(dboxes, d["conf"].to_numpy()))
        for tid, b, cf in upd:
            c = fc.project(Hinv, np.array([[(b[0] + b[2]) / 2, b[3]]]))[0]
            ov = iou(np.array([b]), dboxes)[0] if len(dboxes) else np.zeros(0)
            det_cls = int(dcls[ov.argmax()]) if len(ov) and ov.max() > 0.5 else -1
            recs.append({"frame": fi, "video_ms": fi / fps * 1000, "track_id": int(tid),
                         "x0": b[0], "y0": b[1], "x1": b[2], "y1": b[3], "conf": float(cf), "det_cls": det_cls,
                         "x": c[0], "y": c[1], "calib_ok": calib_ok[fi], "colour": torso_colour(frame, b)})
        balls = det[(det["frame"] == fi) & (det["cls"] == BALL)].sort_values("conf", ascending=False).head(1)
        for _, bb in balls.iterrows():
            recs.append({"frame": fi, "video_ms": fi / fps * 1000, "track_id": -1, "x0": bb.x0, "y0": bb.y0,
                         "x1": bb.x1, "y1": bb.y1, "conf": bb.conf, "x": np.nan, "y": np.nan,
                         "calib_ok": calib_ok[fi], "colour": np.full(3, np.nan)})
    t = pd.DataFrame(recs)

    pl = t[t["track_id"] >= 0].copy()
    if pl["det_cls"].isin([ZGZ, OPP, REF]).any():
        # Our trained detector already says who is who: majority vote of its class along each track.
        vote = pl[pl["det_cls"].isin([ZGZ, OPP, REF])].groupby("track_id")["det_cls"].agg(lambda s: s.mode().iloc[0])
        t["team"] = t["track_id"].map(vote).map({ZGZ: "zaragoza", OPP: "opponent", REF: "referee"})
    else:
        t = _teams_by_colour(t, pl)
    t.loc[t["track_id"] < 0, "team"] = "ball"
    return _finish(t, pl, frames, calib_ok, out, clip, Hs, fps, step, render)


def _teams_by_colour(t: pd.DataFrame, pl: pd.DataFrame) -> pd.DataFrame:
    """Generic detector: k-means (two teams + referees) on torso colour, then a vote per track."""
    X = np.vstack(pl["colour"].to_numpy())
    X[:, 1:] = (X[:, 1:] - 128) * 2.5                  # weight colour (a*, b*) over brightness: grey refs vs yellow/white
    good = ~np.isnan(X).any(1)
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 100, 0.5)
    _, lab, centres = cv2.kmeans(X[good].astype(np.float32), 3, None, crit, 10, cv2.KMEANS_PP_CENTERS)
    pl.loc[pl.index[good], "cluster"] = lab.ravel()
    vote = pl.groupby("track_id")["cluster"].agg(lambda s: s.mode().iloc[0] if s.notna().any() else np.nan)
    sizes = pl.groupby(pl["track_id"].map(vote))["track_id"].nunique()
    ref_cluster = sizes.idxmin()                         # fewest tracks -> referees
    teams = [c for c in range(3) if c != ref_cluster]
    dark = min(teams, key=lambda c: centres[c][0])       # darker jerseys (L*)
    names = {dark: "dark", [c for c in teams if c != dark][0]: "light", ref_cluster: "referee"}
    t["team"] = t["track_id"].map(vote).map(names)
    return t


def _finish(t, pl, frames, calib_ok, out, clip, Hs, fps, step, render):
    # Smooth positions per track (rolling median, 5 samples).
    t = t.sort_values(["track_id", "frame"])
    for col in ("x", "y"):
        t[col + "_s"] = t.groupby("track_id")[col].transform(lambda s: s.rolling(5, center=True, min_periods=1).median())
    t.drop(columns=["colour"]).to_csv(out / "tracks.csv", index=False)
    summary = {"frames": len(frames), "tracks": int(pl["track_id"].nunique()),
               "tracks_by_team": t[t.track_id >= 0].groupby("team")["track_id"].nunique().to_dict(),
               "calibrated_frames": float(np.mean(list(calib_ok.values()))),
               "mean_players_per_frame": float(t[(t.track_id >= 0) & (t.team != "referee")].groupby("frame").size().mean()),
               "ball_detected_frames": float(t[t.track_id < 0]["frame"].nunique() / len(frames))}
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    if render:
        render_video(clip, out, t, Hs, frames, fps, step)


COL = {"dark": (40, 40, 40), "light": (0, 215, 255), "zaragoza": (46, 16, 200), "opponent": (95, 58, 31),
       "referee": (160, 160, 160), "ball": (0, 120, 255)}


def render_video(clip, out, t, Hs, frames, fps, step):
    mm, to_px = fc.minimap(scale=22, margin=20)
    cap = cv2.VideoCapture(str(clip))
    W, Hh = 1280, 720
    pad_h = mm.shape[0] + 20
    vw = cv2.VideoWriter(str(out / "tracking_test.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), fps / step, (W, Hh + pad_h))
    by_frame = dict(tuple(t.groupby("frame")))
    for fi, frame in iter_frames(cap, frames):
        fc.draw_on_image(frame, Hs[fi], (0, 255, 255), 1)
        m = mm.copy()
        for _, r in by_frame.get(fi, pd.DataFrame()).iterrows():
            c = COL.get(r["team"], (255, 0, 255))
            p0, p1 = (int(r.x0), int(r.y0)), (int(r.x1), int(r.y1))
            cv2.rectangle(frame, p0, p1, c if r["team"] != "dark" else (255, 255, 255), 2, cv2.LINE_AA)
            if r.track_id >= 0:
                cv2.putText(frame, str(int(r.track_id)), (p0[0], p0[1] - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                            (255, 255, 255), 1, cv2.LINE_AA)
                if np.isfinite(r.x_s):
                    q = to_px([r.x_s, r.y_s])[0].astype(int)
                    cv2.circle(m, tuple(q), 7, c, -1, cv2.LINE_AA)
                    cv2.circle(m, tuple(q), 7, (255, 255, 255), 1, cv2.LINE_AA)
                    cv2.putText(m, str(int(r.track_id)), (q[0] + 8, q[1] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.4,
                                (30, 30, 30), 1, cv2.LINE_AA)
        canvas = np.full((Hh + pad_h, W, 3), 245, np.uint8)
        canvas[:Hh] = frame
        x0 = (W - m.shape[1]) // 2
        canvas[Hh + 10:Hh + 10 + m.shape[0], x0:x0 + m.shape[1]] = m
        cv2.putText(canvas, "Zaragoza Tracking Studio - prototype (YOLO11s + ByteTrack + court homography)",
                    (10, Hh + pad_h - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (80, 80, 80), 1, cv2.LINE_AA)
        vw.write(canvas)
    vw.release()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["detect", "calibrate", "track"])
    ap.add_argument("--clip", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--model", type=Path, default=ROOT / "models" / "yolo11s_1280x736.onnx")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--end", type=int)
    ap.add_argument("--step", type=int, default=2, help="Process every n-th frame (1 = all 25 fps)")
    ap.add_argument("--h0", type=Path, help="Court-to-image homography of the first frame (.npy)")
    ap.add_argument("--seeds", type=Path, help="JSON list of {video_ms, H} manual calibrations (court->image)")
    ap.add_argument("--no-render", action="store_true")
    a = ap.parse_args()
    if a.stage == "detect":
        detect(a.clip, a.out, a.model, a.start, a.end, a.step)
    elif a.stage == "calibrate":
        seeds = None
        if a.seeds:
            fps = cv2.VideoCapture(str(a.clip)).get(cv2.CAP_PROP_FPS)
            seeds = [(int(round(s["video_ms"] / 1000 * fps)), np.array(s["H"], float))
                     for s in json.loads(a.seeds.read_text())]
        calibrate(a.clip, a.out, a.h0, seeds=seeds)
    else:
        track(a.clip, a.out, a.h0, not a.no_render)


if __name__ == "__main__":
    main()

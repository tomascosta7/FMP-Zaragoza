"""Score a tracking run against the held-out evaluation labels (Studio: Labelling · evaluation set).

Matches, frame by frame, the labelled boxes with the boxes of the run (tracks.csv):
  - people (Zaragoza, opponent, referee): Hungarian matching on IoU >= 0.5, then team accuracy of the matches;
  - ball: hit when the predicted ball centre is within 12 px of the labelled centre (or IoU >= 0.3);
  - position: foot point of each matched pair projected with the frame homography -> distance in metres
    (box error only: the court calibration error is measured separately).
  - identities (when shirt numbers are labelled): purity of every track (share of its matched boxes with
    its majority shirt number), identity switches, tracks per player, and the same for the global chains
    of stitch_global.py (link precision = links that join two tracks of the same player).

Usage:
  python src/universe/evaluate_tracking.py FEB_2522854 data/zaragoza_universe/_work/FEB_2522854/test30s/run_zgzv2
  python src/universe/evaluate_tracking.py FEB_2522854 <run> --compare <other run> ...   (one row per run)
Writes <run>/evaluation.json.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fiba_court as fc  # noqa: E402

TEAM = {0: "zaragoza", 1: "opponent", 2: "referee"}


def iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    if not len(a) or not len(b):
        return np.zeros((len(a), len(b)))
    x0 = np.maximum(a[:, None, 0], b[None, :, 0]); y0 = np.maximum(a[:, None, 1], b[None, :, 1])
    x1 = np.minimum(a[:, None, 2], b[None, :, 2]); y1 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x1 - x0, 0, None) * np.clip(y1 - y0, 0, None)
    ar = lambda r: (r[:, 2] - r[:, 0]) * (r[:, 3] - r[:, 1])  # noqa: E731
    return inter / (ar(a)[:, None] + ar(b)[None, :] - inter + 1e-9)


def _purity(df: pd.DataFrame, key: str) -> dict:
    """Per unit (track or chain): share of its labelled boxes that carry its majority (team, shirt)."""
    df = df.assign(pid=df["team"] + "#" + df["shirt"])
    g = df.groupby(key)["pid"]
    maj = g.agg(lambda x: x.value_counts().iloc[0])
    n = g.size()
    switches = int(sum((grp.sort_values("frame")["pid"].ne(grp.sort_values("frame")["pid"].shift())).sum() - 1
                       for _, grp in df.groupby(key)))
    per_player = df.groupby("pid")[key].nunique()
    return {"units": int(len(n)), "purity": round(float(maj.sum() / n.sum()), 3), "switches": switches,
            "units_per_player": round(float(per_player.mean()), 2), "players": int(len(per_player))}


def identity_scores(pairs: list, tr: pd.DataFrame) -> dict:
    df = pd.DataFrame(pairs, columns=["frame", "track_id", "team", "shirt"])
    out = {"tracks": _purity(df, "track_id")}
    try:                                                    # global chains (lineup-constrained stitching)
        from stitch_global import stitch_global
        rows = tr[tr["track_id"] >= 0].assign(t_ms=lambda d: d["video_ms"])
        chain_of = {t: k for k, ch in enumerate(stitch_global(rows)) for t in ch}
        dc = df.assign(chain=df["track_id"].map(chain_of)).dropna(subset=["chain"])
        out["chains"] = _purity(dc, "chain")
        # link precision: consecutive tracks of a chain that both have labels -> same player?
        maj = df.assign(pid=df["team"] + "#" + df["shirt"]).groupby("track_id")["pid"].agg(lambda x: x.value_counts().index[0])
        ok = tot = 0
        for ch in stitch_global(rows):
            seq = [t for t in ch if t in maj.index]
            for a, b in zip(seq, seq[1:]):
                tot += 1
                ok += maj[a] == maj[b]
        out["chains"]["link_precision"] = round(ok / tot, 3) if tot else None
        out["chains"]["links_scored"] = tot
    except Exception as e:  # noqa: BLE001
        out["chains"] = {"error": str(e)}
    return out


def evaluate(gid: str, run: Path) -> dict:
    d = ROOT / "data" / "zaragoza_universe" / "labels" / gid / "eval"
    meta = json.loads((d / "frames.json").read_text())
    labels = json.loads((d / "labels.json").read_text()) if (d / "labels.json").exists() else {}
    if not labels:
        raise SystemExit("no evaluation labels yet: label the evaluation frames in the Studio first")
    tr = pd.read_csv(run / "tracks.csv")
    tr["team"] = tr["team"].replace({"dark": "zaragoza", "light": "opponent"})   # prototype runs: colour clusters
    cal = pd.read_parquet(run / "calibration.parquet").set_index("frame")
    fps, start = meta.get("fps", 25), meta["clip_start_ms"]
    id_pairs = []                                            # (frame, track_id, team, shirt) of matched players
    cls_tot = {c: {"gt": 0, "hit": 0} for c in TEAM.values()}
    pred_people, matched, team_ok, errs = 0, 0, 0, []
    ball_gt = ball_hit = ball_pred = ball_fp = 0
    frames_used = 0
    for t, fr in labels.items():
        fi = int(round((int(t) - start) / (1000 / fps)))
        p = tr[tr["frame"] == fi]
        if p.empty and fi not in cal.index:
            continue                                        # frame not processed by this run
        frames_used += 1
        gt = fr["boxes"]
        gp = [b for b in gt if b["cls"] in TEAM]
        gb = [b for b in gt if b["cls"] == 3]
        pp = p[p["team"].isin(TEAM.values())]
        pb = p[p["team"] == "ball"]
        pred_people += len(pp)
        for b in gp:
            cls_tot[TEAM[b["cls"]]]["gt"] += 1
        A = np.array([[b["x0"], b["y0"], b["x1"], b["y1"]] for b in gp]).reshape(-1, 4)
        B = pp[["x0", "y0", "x1", "y1"]].to_numpy().reshape(-1, 4)
        M = iou_matrix(A, B)
        if M.size:
            r, c = linear_sum_assignment(-M)
            Hinv = np.linalg.inv(np.array(json.loads(cal.at[fi, "H"]))) if fi in cal.index else None
            for i, j in zip(r, c):
                if M[i, j] < 0.5:
                    continue
                matched += 1
                cls_tot[TEAM[gp[i]["cls"]]]["hit"] += 1
                if gp[i]["cls"] in (0, 1) and gp[i].get("jersey") not in (None, "", "?"):
                    id_pairs.append((fi, int(pp.iloc[j]["track_id"]), TEAM[gp[i]["cls"]], str(gp[i]["jersey"])))
                team_ok += pp.iloc[j]["team"] == TEAM[gp[i]["cls"]]
                if Hinv is not None:
                    g = fc.project(Hinv, np.array([[(A[i, 0] + A[i, 2]) / 2, A[i, 3]]]))[0]
                    q = fc.project(Hinv, np.array([[(B[j, 0] + B[j, 2]) / 2, B[j, 3]]]))[0]
                    errs.append(float(np.hypot(*(g - q))))
        ball_gt += len(gb)
        ball_pred += len(pb)
        for _, q in pb.iterrows():
            qc = np.array([(q.x0 + q.x1) / 2, (q.y0 + q.y1) / 2])
            hit = any(np.hypot(*(qc - [(b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2])) <= 12
                      or iou_matrix(np.array([[q.x0, q.y0, q.x1, q.y1]]),
                                    np.array([[b["x0"], b["y0"], b["x1"], b["y1"]]]))[0, 0] >= 0.3 for b in gb)
            ball_hit += hit and len(gb) > 0
            ball_fp += not hit
    gt_people = sum(v["gt"] for v in cls_tot.values())
    identities = identity_scores(id_pairs, tr) if id_pairs else None
    e = np.array(errs)
    return {
        "run": str(run.relative_to(ROOT)) if run.is_relative_to(ROOT) else str(run), "frames": frames_used,
        "people": {"labelled": gt_people, "predicted": pred_people, "matched": matched,
                   "recall": round(matched / max(gt_people, 1), 3), "precision": round(matched / max(pred_people, 1), 3),
                   "team_accuracy": round(team_ok / max(matched, 1), 3),
                   "recall_by_class": {k: round(v["hit"] / max(v["gt"], 1), 3) for k, v in cls_tot.items()}},
        "ball": {"labelled": ball_gt, "predicted": ball_pred, "recall": round(ball_hit / max(ball_gt, 1), 3),
                 "precision": round((ball_pred - ball_fp) / max(ball_pred, 1), 3)},
        "identities": identities,
        "foot_error_m": {"median": round(float(np.median(e)), 2) if len(e) else None,
                         "p90": round(float(np.percentile(e, 90)), 2) if len(e) else None},
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("game")
    ap.add_argument("run", type=Path)
    ap.add_argument("--compare", type=Path, nargs="*", default=[])
    a = ap.parse_args()
    rows = []
    for run in [a.run, *a.compare]:
        run = run if run.is_absolute() else ROOT / run
        res = evaluate(a.game, run)
        (run / "evaluation.json").write_text(json.dumps(res, indent=2))
        rows.append(res)
        print(json.dumps(res, indent=2))
    if len(rows) > 1:
        print(pd.DataFrame([{"run": Path(r["run"]).name, "people recall": r["people"]["recall"],
                             "people precision": r["people"]["precision"], "team acc": r["people"]["team_accuracy"],
                             "ball recall": r["ball"]["recall"], "ball precision": r["ball"]["precision"],
                             "foot err median (m)": r["foot_error_m"]["median"]} for r in rows]).to_string(index=False))


if __name__ == "__main__":
    main()

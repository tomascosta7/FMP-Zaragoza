"""Identify players in the tracking of a game.

1. Stitch tracklets: a track that ends and another of the same team that starts shortly after,
   close by on the court, are joined into one chain (same player).
2. Candidates: the official lineups (FEB substitutions) say which 5 players of each team are on
   court at every moment, so each chain has only ~5 possible identities.
3. Jersey OCR: the number on the shirt is read on the clearest frames of the chain and voted
   against the candidates' numbers.
4. Looks: appearance.py learns each player from the tracks already named (evaluation labels and Review
   screen) and names the other tracks when it is sure (id_method = appearance).
5. Apply: manual assignments (Review screen) and confident OCR votes are written to
   player_tracking.player_id (id_method = manual / jersey_ocr / stitched).

Files: data/zaragoza_universe/labels/<game>/identities.json (chains + suggestions)
       data/zaragoza_universe/labels/<game>/assignments.json ({track_id: player_id}, manual)

Usage:
    python src/universe/identify_players.py FEB_2522854 [--no-ocr] [--video PATH]
    python src/universe/identify_players.py FEB_2522854 --apply-only
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from schema import SEASON  # noqa: E402

ROOT = HERE.parents[1]
UNIVERSE = ROOT / "data" / "zaragoza_universe"
PROCESSED = UNIVERSE / f"season={SEASON}" / "processed"
ZGZ = 1008630


def gdir(gid: str) -> Path:
    return PROCESSED / "games" / f"game_id={gid}"


def ldir(gid: str) -> Path:
    d = UNIVERSE / "labels" / gid
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_json(p: Path, default):
    return json.loads(p.read_text()) if p.exists() else default


# ----------------------------------------------------------------------------- 1. stitching
def track_table(pt: pd.DataFrame) -> pd.DataFrame:
    """One row per track: team, first/last time (s) and position (m)."""
    g = pt[pt["team_id"].notna()].sort_values("video_time_ms").groupby("track_id")
    return pd.DataFrame({"team_id": g["team_id"].first().astype(int), "t0": g["video_time_ms"].min() / 1000,
                         "t1": g["video_time_ms"].max() / 1000, "x0": g["x"].first(), "y0": g["y"].first(),
                         "x1": g["x"].last(), "y1": g["y"].last()})


# ---- names given by hand, kept as boxes (frame + box + player), so they survive a new tracking run
def anchors_from_labels(gid: str) -> list[dict]:
    """Shirt numbers typed on the evaluation frames (labels/<game>/eval)."""
    d = ldir(gid) / "eval"
    labels, meta = load_json(d / "labels.json", {}), load_json(d / "frames.json", {})
    if not labels:
        return []
    ros = pd.read_parquet(PROCESSED / "catalog" / "rosters.parquet").query("game_id == @gid")
    ids = {(int(t), str(j)): int(p) for t, j, p in zip(ros["team_id"], ros["jersey"], ros["player_id"])}
    opp = next(int(t) for t in ros["team_id"].unique() if int(t) != ZGZ)
    shift = 1 if meta.get("clip") else 0                   # the test clip starts one frame before its nominal time
    out = []
    for t, fr in labels.items():
        seen: dict = {}
        for b in fr["boxes"]:
            if b["cls"] in (0, 1) and b.get("jersey"):
                seen.setdefault((b["cls"], str(b["jersey"])), []).append(b)
        for (cls, num), bs in seen.items():                # a number typed twice in a frame is a slip: skip both
            p = ids.get((ZGZ if cls == 0 else opp, num))
            if len(bs) == 1 and p:
                out.append({"frame": round(int(t) / 40) - shift, "box": [bs[0][c] for c in ("x0", "y0", "x1", "y1")],
                            "player_id": p})
    return out


def names_from_anchors(anchors: list[dict], boxes: pd.DataFrame) -> dict[int, int]:
    """Anchors -> {track_id: player_id} for the current tracks (IoU >= 0.5, clear majority)."""
    by = {int(f): g for f, g in boxes[boxes["frame_index"].isin({a["frame"] for a in anchors})].groupby("frame_index")}
    votes: dict[int, list[int]] = {}
    for a in anchors:
        g = by.get(int(a["frame"]))
        if g is None:
            continue
        x0, y0, x1, y1 = a["box"]
        w = np.clip(np.minimum(g["x1"], x1) - np.maximum(g["x0"], x0), 0, None)
        h = np.clip(np.minimum(g["y1"], y1) - np.maximum(g["y0"], y0), 0, None)
        ov = w * h / ((g["x1"] - g["x0"]) * (g["y1"] - g["y0"]) + (x1 - x0) * (y1 - y0) - w * h)
        if ov.max() >= 0.5:
            votes.setdefault(int(g.loc[ov.idxmax(), "track_id"]), []).append(int(a["player_id"]))
    best = {t: max(set(v), key=v.count) for t, v in votes.items()}
    return {t: p for t, p in best.items() if votes[t].count(p) >= 0.7 * len(votes[t])}


def track_anchors(boxes: pd.DataFrame, tracks: list[int], player_id: int, per_track: int = 5) -> list[dict]:
    out = []
    for _, g in boxes[boxes["track_id"].isin(tracks)].groupby("track_id"):
        for r in g.sort_values("frame_index").iloc[np.linspace(0, len(g) - 1, min(per_track, len(g))).astype(int)].itertuples():
            out.append({"frame": int(r.frame_index), "box": [float(r.x0), float(r.y0), float(r.x1), float(r.y1)],
                        "player_id": int(player_id)})
    return out


def load_boxes(gid: str) -> pd.DataFrame:
    fs = sorted((UNIVERSE / "_work" / gid / "boxes").glob("*.parquet"))
    return pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True) if fs else pd.DataFrame()


def stitch(pt: pd.DataFrame, names: dict[int, int] | None = None, max_gap_s: float = 1.5) -> list[list[int]]:
    names = names or {}
    g = pt.sort_values("video_time_ms").groupby("track_id")
    tr = pd.DataFrame({"team": g["team_id"].first(), "t0": g["video_time_ms"].min(), "t1": g["video_time_ms"].max(),
                       "x0": g["x"].first(), "y0": g["y"].first(), "x1": g["x"].last(), "y1": g["y"].last(),
                       "n": g.size()})
    tr = tr[tr["team"].notna()]
    cands = []
    for a, ra in tr.iterrows():
        nxt = tr[(tr["team"] == ra.team) & (tr["t0"] > ra.t1) & (tr["t0"] - ra.t1 <= max_gap_s * 1000)]
        for b, rb in nxt.iterrows():
            gap = (rb.t0 - ra.t1) / 1000
            dist = float(np.hypot(rb.x0 - ra.x1, rb.y0 - ra.y1))
            # Near in time and space, and never two different names (or a named and an unnamed track).
            if dist <= 1.0 + 4.0 * gap and names.get(int(a)) == names.get(int(b)):
                cands.append((dist + 2.0 * gap, a, b))
    succ, pred = {}, {}
    for _, a, b in sorted(cands):
        if a not in succ and b not in pred:
            succ[a], pred[b] = b, a
    chains = []
    for t in tr.index:
        if t in pred:
            continue
        chain = [t]
        while chain[-1] in succ:
            chain.append(succ[chain[-1]])
        chains.append([int(x) for x in chain])
    return chains


# ----------------------------------------------------------------------------- 2. candidates
def on_court(lineups: pd.DataFrame, home_id: int, team_id: int, e0: float, e1: float) -> list[int]:
    col = "home_players_json" if team_id == home_id else "away_players_json"
    lu = lineups[(lineups["end_elapsed_s"] >= e0) & (lineups["start_elapsed_s"] <= e1)]
    ids: list[int] = []
    for s in lu[col]:
        for p in json.loads(s):
            if p not in ids:
                ids.append(int(p))
    return ids


# ----------------------------------------------------------------------------- 3. jersey OCR
_DIG = re.compile(r"\d{1,2}")


def tesseract_path() -> str | None:
    """The OCR program, also in the Homebrew folders (not always on the PATH of the app)."""
    return shutil.which("tesseract") or next((p for p in ("/opt/homebrew/bin/tesseract", "/usr/local/bin/tesseract")
                                              if Path(p).exists()), None)


def ocr_numbers(crops: list[np.ndarray]) -> list[list[str]]:
    """Read 1-2 digit numbers on torso crops (each tried normal and inverted). Batched like video_sync."""
    th, tw = 90, 120
    tiles = []
    for c in crops:
        g = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY)
        g = cv2.resize(g, (tw, th), interpolation=cv2.INTER_CUBIC)
        g = cv2.equalizeHist(g)
        tiles += [g, 255 - g]
    out: list[list[str]] = [[] for _ in crops]
    if not tiles:
        return out
    with tempfile.TemporaryDirectory() as tmp:
        for b0 in range(0, len(tiles), 60):
            chunk = tiles[b0:b0 + 60]
            stack = np.full((th * len(chunk), tw), 255, np.uint8)
            for i, tl in enumerate(chunk):
                stack[i * th:(i + 1) * th] = tl
            p = Path(tmp) / "s.png"
            cv2.imwrite(str(p), stack)
            tsv = subprocess.run([tesseract_path(), str(p), "-", "--psm", "6", "-c", "tessedit_char_whitelist=0123456789", "tsv"],
                                 capture_output=True, text=True).stdout
            for line in tsv.splitlines()[1:]:
                c = line.split("\t")
                if len(c) < 12 or not c[11].strip() or float(c[10]) < 40:
                    continue
                k = (b0 + (int(c[7]) + int(c[9]) // 2) // th) // 2
                if 0 <= k < len(out):
                    out[k] += _DIG.findall(c[11])
    return out


def torso(img: np.ndarray, b) -> np.ndarray | None:
    x0, y0, x1, y1 = [int(v) for v in b]
    h = y1 - y0
    c = img[max(0, y0 + int(0.12 * h)):y0 + int(0.55 * h), max(0, x0):x1]
    return c if c.size and h >= 70 else None


# ----------------------------------------------------------------------------- main steps
def identify(gid: str, use_ocr: bool, video: Path | None) -> dict:
    g = gdir(gid)
    pt = pd.read_parquet(g / "player_tracking.parquet")
    pt = pt[pt["id_method"] != "referee"]
    fr = pd.read_parquet(g / "tracking_frames.parquet").set_index("frame_index")
    lineups = pd.read_parquet(g / "lineups.parquet")
    games = pd.read_parquet(PROCESSED / "catalog" / "games.parquet")
    home_id = int(games.loc[games["game_id"] == gid, "home_team_id"].iloc[0])
    rosters = pd.read_parquet(PROCESSED / "catalog" / "rosters.parquet")
    jersey = rosters[rosters["game_id"] == gid].set_index("player_id")["jersey"].astype(str).to_dict()
    boxes = load_boxes(gid)
    boxes = boxes[boxes["track_id"].isin(pt["track_id"])] if len(boxes) else boxes
    if video is None:
        vs = pd.read_parquet(g / "video_sources.parquet")
        sys.path.insert(0, str(ROOT / "studio" / "backend"))
        from common import map_path
        video = map_path(vs["local_path"].iloc[0])

    # Names given by hand, found again on the current tracks; then the looks of the named players.
    manual, looks = {}, {}
    if len(boxes):
        tr = track_table(pt)
        ros = rosters[rosters["game_id"] == gid].set_index("player_id")["team_id"].astype(int).to_dict()
        manual = names_from_anchors(anchors_from_labels(gid), boxes)
        manual.update(names_from_anchors(load_json(ldir(gid) / "name_anchors.json", []), boxes))   # Review wins
        manual = {t: p for t, p in manual.items() if t in tr.index and tr.at[t, "team_id"] == ros.get(p)}
        (ldir(gid) / "assignments.json").write_text(json.dumps({str(t): p for t, p in manual.items()}, indent=1))
        el = pt.merge(fr[["elapsed_s"]], left_on="frame_index", right_index=True).groupby("track_id")["elapsed_s"].agg(["min", "max"])
        cand = {int(t): on_court(lineups, home_id, int(tr.at[t, "team_id"]), el.at[t, "min"] - 3, el.at[t, "max"] + 3)
                for t in tr.index if t in el.index}
        if len(manual) >= 5:
            import appearance
            ids, X = appearance.crop_features(video, boxes, every=3 if len(boxes) < 60000 else 6)
            looks = appearance.name_tracks(tr, ids, X, manual, cand)
    (ldir(gid) / "looks.json").write_text(json.dumps({str(t): p for t, p in looks.items()}, indent=1))
    chains = stitch(pt, {**looks, **manual})

    # OCR: pick the clearest (tallest) boxes of every chain, read them in one pass over the video.
    ocr_votes: dict[int, dict[str, int]] = {}
    if use_ocr and tesseract_path() is None:           # optional step: never stop the pipeline for it
        print("tesseract not found: shirt numbers are not read, name the players in the Review screen")
        use_ocr = False
    if use_ocr and len(boxes):
        picks = []
        for ci, ch in enumerate(chains):
            b = boxes[boxes["track_id"].isin(ch)].assign(h=lambda d: d.y1 - d.y0).nlargest(10, "h")
            picks += [(int(r.frame_index), ci, (r.x0, r.y0, r.x1, r.y1)) for r in b.itertuples()]
        picks.sort()
        cap = cv2.VideoCapture(str(video))
        crops, owners = [], []
        cur = pos = None
        img = None
        for k, (fi, ci, b) in enumerate(picks):
            if fi != cur:
                if pos is None or not 0 <= fi - pos <= 250:   # seek only for long jumps: reading on is much faster
                    cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
                else:
                    for _ in range(fi - pos):
                        cap.grab()
                ok, img = cap.read()
                pos = fi + 1
                cur = fi if ok else None
            if cur is None:
                continue
            c = torso(img, b)
            if c is not None:
                crops.append(c)
                owners.append(ci)
            if k % 200 == 0:
                print(f"PROGRESS ocr {k}/{len(picks)}", flush=True)
        for ci, nums in zip(owners, ocr_numbers(crops)):
            for n in nums:
                ocr_votes.setdefault(ci, {}).setdefault(n.lstrip("0") or "0", 0)
                ocr_votes[ci][n.lstrip("0") or "0"] += 1

    out = []
    for ci, ch in enumerate(chains):
        rows = pt[pt["track_id"].isin(ch)]
        team = int(rows["team_id"].iloc[0])
        t0, t1 = float(rows["video_time_ms"].min()), float(rows["video_time_ms"].max())
        el = fr.loc[fr.index.intersection(rows["frame_index"].unique()), "elapsed_s"]
        cands = on_court(lineups, home_id, team, float(el.min()), float(el.max())) if len(el) else []
        votes = ocr_votes.get(ci, {})
        sugg = []
        for p in cands:
            v = votes.get(jersey.get(p, "?"), 0)
            sugg.append({"player_id": p, "jersey": jersey.get(p), "ocr_votes": v})
        sugg.sort(key=lambda s: -s["ocr_votes"])
        best_box = boxes[boxes["track_id"].isin(ch)].assign(h=lambda d: d.y1 - d.y0).nlargest(1, "h") if len(boxes) else pd.DataFrame()
        out.append({"chain_id": f"C{ci:04d}", "team_id": team, "zaragoza": team == ZGZ, "tracks": ch,
                    "start_ms": t0, "end_ms": t1, "frames": int(len(rows)), "candidates": sugg,
                    "ocr_total": int(sum(votes.values())),
                    "thumb": None if best_box.empty else {"frame": int(best_box.frame_index.iloc[0]),
                                                          "ms": float(best_box.video_time_ms.iloc[0]),
                                                          "box": [float(best_box[c].iloc[0]) for c in ("x0", "y0", "x1", "y1")]}})
    (ldir(gid) / "identities.json").write_text(json.dumps({"chains": out}, indent=1))
    stats = apply(gid)
    return {"tracks": int(pt["track_id"].nunique()), "chains": len(chains), **stats}


def apply(gid: str) -> dict:
    """Write identities into player_tracking: manual first, then confident jersey OCR, else stitched."""
    g = gdir(gid)
    pt = pd.read_parquet(g / "player_tracking.parquet")
    ident = load_json(ldir(gid) / "identities.json", {"chains": []})["chains"]
    manual = {int(k): int(v) for k, v in load_json(ldir(gid) / "assignments.json", {}).items()}
    looks = {int(k): int(v) for k, v in load_json(ldir(gid) / "looks.json", {}).items()}
    pid, how = {}, {}
    for ch in ident:
        chosen = [manual[t] for t in ch["tracks"] if t in manual]
        if chosen:
            p, m = max(set(chosen), key=chosen.count), "manual"
        else:
            best = ch["candidates"][0] if ch["candidates"] else None
            total = ch.get("ocr_total", 0)
            if best and best["ocr_votes"] >= 3 and best["ocr_votes"] >= 0.6 * total:
                p, m = best["player_id"], "jersey_ocr"
            else:
                p, m = None, "stitched"
        for t in ch["tracks"]:                         # a track named by hand keeps its own name
            pid[t], how[t] = ((manual[t], "manual") if t in manual else
                              (looks[t], "appearance") if t in looks and m != "manual" else (p, m))
    players = pt["id_method"] != "referee"
    pt.loc[players, "player_id"] = pt.loc[players, "track_id"].map(pid).astype("float64")
    pt.loc[players, "id_method"] = pt.loc[players, "track_id"].map(how).fillna("unidentified")
    pt.to_parquet(g / "player_tracking.parquet", index=False)
    p = pt[players]
    return {"identified_share": round(float(p["player_id"].notna().mean()), 3) if len(p) else 0.0,
            "by_method": p["id_method"].value_counts().to_dict()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("game_id")
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--video", type=Path)
    ap.add_argument("--apply-only", action="store_true")
    a = ap.parse_args()
    res = apply(a.game_id) if a.apply_only else identify(a.game_id, not a.no_ocr, a.video)
    print(json.dumps(res, indent=2, default=str))


if __name__ == "__main__":
    main()

"""Identify players in the tracking of a game.

1. Stitch tracklets: a track that ends and another of the same team that starts shortly after,
   close by on the court, are joined into one chain (same player).
2. Candidates: the official lineups (FEB substitutions) say which 5 players of each team are on
   court at every moment, so each chain has only ~5 possible identities.
3. Jersey OCR: the number on the shirt is read on the clearest frames of the chain and voted
   against the candidates' numbers.
4. Apply: manual assignments (Review screen) and confident OCR votes are written to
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
def stitch(pt: pd.DataFrame, max_gap_s: float = 2.0) -> list[list[int]]:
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
            if dist <= 1.5 + 7.0 * gap:                    # a player cannot run more than ~7 m/s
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
            tsv = subprocess.run(["tesseract", str(p), "-", "--psm", "6", "-c", "tessedit_char_whitelist=0123456789", "tsv"],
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
    chains = stitch(pt)

    boxes = pd.concat([pd.read_parquet(f) for f in sorted((UNIVERSE / "_work" / gid / "boxes").glob("*.parquet"))]) \
        if (UNIVERSE / "_work" / gid / "boxes").exists() else pd.DataFrame()
    boxes = boxes[boxes["track_id"].isin(pt["track_id"])] if len(boxes) else boxes

    # OCR: pick the clearest (tallest) boxes of every chain, read them in one pass over the video.
    ocr_votes: dict[int, dict[str, int]] = {}
    if use_ocr and len(boxes):
        if video is None:
            vs = pd.read_parquet(g / "video_sources.parquet")
            sys.path.insert(0, str(ROOT / "studio" / "backend"))
            from common import map_path
            video = map_path(vs["local_path"].iloc[0])
        picks = []
        for ci, ch in enumerate(chains):
            b = boxes[boxes["track_id"].isin(ch)].assign(h=lambda d: d.y1 - d.y0).nlargest(10, "h")
            picks += [(int(r.frame_index), ci, (r.x0, r.y0, r.x1, r.y1)) for r in b.itertuples()]
        picks.sort()
        cap = cv2.VideoCapture(str(video))
        crops, owners = [], []
        cur = None
        img = None
        for k, (fi, ci, b) in enumerate(picks):
            if fi != cur:
                cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
                ok, img = cap.read()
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
        for t in ch["tracks"]:
            pid[t], how[t] = p, m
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

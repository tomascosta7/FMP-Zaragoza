"""Sync a broadcast video with the game clock by reading the on-screen scorebug (OCR).

1. Read the scorebug (period + game clock) on every video keyframe (every 2 s on Siroko TV).
2. Clean the readings: per period the clock can only stay or go down as the video moves on.
3. Save the clean readings as video_anchors (method = scoreboard_ocr).
4. Give every official event, possession and quality interval its position in the video
   (video_time_ms), interpolating between readings while the clock runs.

Needs ffmpeg, ffprobe and tesseract (macOS: brew install ffmpeg tesseract).

Usage:
    python src/universe/video_sync.py FEB_2522854
    python src/universe/video_sync.py FEB_2522854 --crop 135:40:845:600   # scorebug box w:h:x:y (720p)
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from schema import SCHEMA_VERSION, SEASON, TABLES, conform  # noqa: E402

ROOT = HERE.parents[1]
GAMES = ROOT / "data" / "zaragoza_universe" / f"season={SEASON}" / "processed" / "games"
WORK = ROOT / "data" / "zaragoza_universe" / "_work"
TILE_W, TILE_H, BATCH = 270, 80, 60
READ = re.compile(r"([1-4])\s*[°ºo0]?\s*(?:(\d{1,2})[:.](\d{2})|(\d{1,2})[.,](\d))")


def keyframe_times(video: Path) -> np.ndarray:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey",
                          "-show_entries", "frame=best_effort_timestamp_time", "-of", "csv=p=0", str(video)],
                         capture_output=True, text=True, check=True).stdout
    return np.array([float(x) for x in out.split() if x.strip()])


def extract_tiles(video: Path, crop: str, folder: Path) -> list[Path]:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-skip_frame", "nokey", "-i", str(video),
                    "-vsync", "passthrough",
                    "-vf", f"crop={crop},format=gray,scale={TILE_W}:{TILE_H},negate",
                    str(folder / "t_%06d.png")], check=True)
    return sorted(folder.glob("t_*.png"))


def parse(text: str) -> tuple[int, float] | None:
    m = READ.search(text.replace(" ", ""))
    if not m:
        return None
    period = int(m.group(1))
    if m.group(2) is not None:
        mm, ss = int(m.group(2)), int(m.group(3))
        if mm > 10 or ss > 59:
            return None
        return period, mm * 60 + ss
    return period, int(m.group(4)) + int(m.group(5)) / 10   # last minute: "45.3"


def ocr(tiles: list[Path]) -> list[tuple[int, float] | None]:
    """OCR tiles in batches; a vertical stack per tesseract call, lines mapped back by position."""
    res: list[tuple[int, float] | None] = [None] * len(tiles)
    with tempfile.TemporaryDirectory() as tmp:
        for b0 in range(0, len(tiles), BATCH):
            chunk = tiles[b0:b0 + BATCH]
            stack = Image.new("L", (TILE_W, TILE_H * len(chunk)), 255)
            for i, f in enumerate(chunk):
                stack.paste(Image.open(f), (0, TILE_H * i))
            p = Path(tmp) / "stack.png"
            stack.save(p)
            tsv = subprocess.run(["tesseract", str(p), "-", "--psm", "6", "-c",
                                  "tessedit_char_whitelist=0123456789:.,°º", "tsv"],
                                 capture_output=True, text=True).stdout
            words: dict[int, list[tuple[int, str]]] = {}
            for line in tsv.splitlines()[1:]:
                c = line.split("\t")
                if len(c) < 12 or not c[11].strip():
                    continue
                left, top, h = int(c[6]), int(c[7]), int(c[9])
                words.setdefault((top + h // 2) // TILE_H, []).append((left, c[11]))
            for i, w in words.items():
                if 0 <= i < len(chunk):
                    res[b0 + i] = parse(" ".join(t for _, t in sorted(w)))
    return res


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Keep readings consistent with a game clock: periods in order, clock non-increasing."""
    df = df.dropna(subset=["period"]).copy()
    # Period must be the running mode (removes single misreads of the period digit).
    df["period"] = df["period"].rolling(7, center=True, min_periods=1).apply(
        lambda s: pd.Series(s).mode().iloc[0]).astype(int)
    df = df[df["period"].cummax() == df["period"]]
    keep = []
    for _, g in df.groupby("period", sort=True):
        g = g.sort_values("video_s")
        # Reject jumps that break monotonicity (e.g. 7:25 read as 7:29) using a running minimum
        # and a check against the next reading.
        c = g["clock_s"].to_numpy()
        ok = np.ones(len(g), bool)
        best = np.inf
        for i in range(len(c)):
            nxt = c[i + 1] if i + 1 < len(c) else c[i]
            if c[i] > best + 0.05 or (c[i] < nxt - 3):   # goes up, or is lower than the next reading
                ok[i] = False
            else:
                best = min(best, c[i])
        keep.append(g[ok])
    return pd.concat(keep).sort_values("video_s")


def video_time_for(anchors: pd.DataFrame, period: int, clock_s: float) -> float:
    """Video seconds when the clock of `period` reached `clock_s` (interpolated while running)."""
    a = anchors[anchors["period"] == period]
    if a.empty or pd.isna(clock_s):
        return np.nan
    after = a[a["clock_s"] <= clock_s + 1e-6]
    before = a[a["clock_s"] > clock_s + 1e-6]
    if after.empty:
        # End of period: the scorebug usually disappears at the buzzer -> extrapolate a running clock.
        last = a.iloc[-1]
        return last["video_s"] + (last["clock_s"] - clock_s) if last["clock_s"] - clock_s <= 10 else np.nan
    t2, c2 = after["video_s"].iloc[0], after["clock_s"].iloc[0]
    if before.empty:
        return t2
    t1, c1 = before["video_s"].iloc[-1], before["clock_s"].iloc[-1]
    dt, dc = t2 - t1, c1 - c2
    if dc > 0 and 0.6 <= dt / dc <= 1.6:        # clock was running between the two readings
        return t1 + (c1 - clock_s) * dt / dc
    return t2


def apply_sync(gdir: Path) -> dict:
    """Fill video_time_ms / start_video_ms / end_video_ms from video_anchors. Safe to re-run."""
    va = pd.read_parquet(gdir / "video_anchors.parquet")
    if va.empty:
        return {}
    a = va.rename(columns={"video_time_ms": "video_ms"}).assign(video_s=lambda d: d["video_ms"] / 1000)
    a = a.sort_values("video_s")
    ends: dict[int, float] = {}
    stats = {}
    ev = pd.read_parquet(gdir / "official_events.parquet")
    ev["video_time_ms"] = [video_time_for(a, int(p), c) * 1000 for p, c in zip(ev["period"], ev["clock_s"])]
    for name in ["official_events", "shots", "rebounds", "turnovers", "fouls"]:
        df = pd.read_parquet(gdir / f"{name}.parquet")
        df["video_time_ms"] = df["event_id"].map(ev.set_index("event_id")["video_time_ms"])
        df.to_parquet(gdir / f"{name}.parquet", index=False)
        stats[name] = float(df["video_time_ms"].notna().mean()) if len(df) else 1.0
    # Possessions and quality intervals use elapsed seconds -> (period, clock).
    def at_elapsed(e: float, end: bool = False) -> float:
        if pd.isna(e):
            return np.nan
        per = min(int(e // 600) + 1, 4) if not end else min(int((e - 1e-6) // 600) + 1, 4)
        clock = per * 600 - e
        return video_time_for(a, per, clock) * 1000
    po = pd.read_parquet(gdir / "possessions.parquet")
    po["start_video_ms"] = po["start_elapsed_s"].map(at_elapsed)
    po["end_video_ms"] = po["end_elapsed_s"].map(lambda e: at_elapsed(e, True))
    po.to_parquet(gdir / "possessions.parquet", index=False)
    q = pd.read_parquet(gdir / "quality_intervals.parquet")
    q["start_video_ms"] = q["start_elapsed_s"].map(at_elapsed)
    q["end_video_ms"] = q["end_elapsed_s"].map(lambda e: at_elapsed(e, True))
    q.to_parquet(gdir / "quality_intervals.parquet", index=False)
    stats["possessions"] = float(po["start_video_ms"].notna().mean())
    return stats


def sync(gid: str, crop: str, video_override: Path | None = None) -> dict:
    gdir = GAMES / f"game_id={gid}"
    vs = pd.read_parquet(gdir / "video_sources.parquet").iloc[0]
    video = video_override or Path(vs["local_path"])
    times = keyframe_times(video)
    with tempfile.TemporaryDirectory() as tmp:       # tiles are temporary, never kept
        tiles = extract_tiles(video, crop, Path(tmp))
        if len(tiles) != len(times):
            raise SystemExit(f"{len(tiles)} tiles vs {len(times)} keyframes: cannot align")
        reads = ocr(tiles)
    (WORK / gid).mkdir(parents=True, exist_ok=True)
    raw = pd.DataFrame({"video_s": times, "period": [r[0] if r else np.nan for r in reads],
                        "clock_s": [r[1] if r else np.nan for r in reads]})
    raw.to_csv(WORK / gid / "scorebug_raw.csv", index=False)
    good = clean(raw)
    anchors = pd.DataFrame({
        "schema_version": SCHEMA_VERSION, "season": SEASON, "game_id": gid,
        "anchor_id": [f"{gid}_A{i:05d}" for i in range(len(good))],
        "video_id": vs["video_id"], "period": good["period"].values, "clock_s": good["clock_s"].values,
        "elapsed_s": ((good["period"] - 1) * 600 + (600 - good["clock_s"])).values,
        "video_time_ms": (good["video_s"] * 1000).values, "method": "scoreboard_ocr",
        "note": f"tesseract on scorebug crop {crop}; keyframes every ~2 s",
    })
    conform(anchors, TABLES["video_anchors"]).to_parquet(gdir / "video_anchors.parquet", index=False)
    stats = apply_sync(gdir)
    return {"keyframes": len(times), "readable": int(raw["period"].notna().sum()), "anchors": len(good),
            "periods": good.groupby("period")["video_s"].agg(["min", "max"]).round(1).to_dict("index"),
            "share_with_video_time": stats}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("game_id", help="Universe game id, e.g. FEB_2522854")
    ap.add_argument("--crop", default="135:40:845:600", help="Scorebug period+clock box w:h:x:y")
    ap.add_argument("--video", type=Path, help="Use this path instead of video_sources.local_path")
    a = ap.parse_args()
    import json
    print(json.dumps(sync(a.game_id, a.crop, a.video), indent=2, default=str))


if __name__ == "__main__":
    main()

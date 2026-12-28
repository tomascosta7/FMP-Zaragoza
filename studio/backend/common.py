"""Shared helpers for the Studio backend."""
from __future__ import annotations

import os
from pathlib import Path


# Where game videos may live (besides the path saved when the game was added).
VIDEO_FOLDERS = [Path(__file__).resolve().parents[2] / "videos", Path.home() / "Documents" / "zaragoza matches"]


def map_path(p: str) -> Path:
    """Optional prefix rewrite for file paths (ZGZ_PATH_MAP="from=>to"), e.g. when running in a VM."""
    rule = os.environ.get("ZGZ_PATH_MAP")
    if rule and "=>" in rule:
        a, b = rule.split("=>", 1)
        if p.startswith(a):
            p = b + p[len(a):]
    path = Path(p)
    if not path.exists():                     # moved: look for the same file name in the known video folders
        for folder in VIDEO_FOLDERS:
            if (folder / path.name).exists():
                return folder / path.name
    return path


# ----------------------------------------------------------------------------- player photos
PLAYER_PHOTOS = Path(__file__).resolve().parents[2] / "assets" / "players"
PHOTO_EXTS = (".jpg", ".jpeg", ".png", ".webp")


def player_photo_file(player_id) -> Path | None:
    """Local photo downloaded by src/scrapers/feb_player_photos.py (assets/players/<team>/<id>.jpg)."""
    pid = str(player_id).strip()
    if not pid.isdigit():
        return None
    for ext in PHOTO_EXTS:
        hits = sorted(PLAYER_PHOTOS.glob(f"*/{pid}{ext}"))
        if hits:
            return hits[0]
    return None


def player_photo_url(player_id) -> str | None:
    """URL the app uses for a photo: always local (never FEB); None = show the placeholder."""
    return f"/api/players/{player_id}/photo" if player_photo_file(player_id) else None


# ----------------------------------------------------------------------------- background jobs
import re
import subprocess
import threading
import time
import uuid

JOBS: dict[str, dict] = {}
_PROGRESS = re.compile(r"PROGRESS (\w+) (\d+)/(\d+)")


def start_job(game_id: str, steps: list[list[str]], cwd: Path, labels: list[str] | None = None) -> dict:
    """Run the commands one after the other in a thread; stdout is streamed so the interface can
    show live progress ("PROGRESS <stage> i/n" lines printed by the pipeline scripts)."""
    job_id = uuid.uuid4().hex[:8]
    JOBS[job_id] = {"id": job_id, "game_id": game_id, "status": "queued", "step": 0, "steps": len(steps),
                    "labels": labels or [], "current": "", "progress": 0.0, "started": time.time(), "log": []}

    def run():
        job = JOBS[job_id]
        for i, cmd in enumerate(steps, 1):
            job.update(step=i, status="running", progress=0.0,
                       current=(labels[i - 1] if labels and i <= len(labels) else " ".join(cmd[1:3])))
            p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
            tail: list[str] = []
            for line in p.stdout:                                    # type: ignore[union-attr]
                m = _PROGRESS.search(line)
                if m:
                    job["progress"] = int(m.group(2)) / max(1, int(m.group(3)))
                else:
                    tail = (tail + [line.rstrip()])[-40:]
            rc = p.wait()
            job["log"].append({"cmd": " ".join(c if "/" not in c else c.split("/")[-1] for c in cmd[1:4]),
                               "returncode": rc, "stdout": "\n".join(tail), "stderr": ""})
            if rc != 0:
                job.update(status="failed", finished=time.time())
                try:                                             # keep the message, to look at it later
                    (cwd / "data" / "zaragoza_universe" / "_work" / "last_error.log").write_text(
                        time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(map(str, cmd)) + "\n" + "\n".join(tail))
                except OSError:
                    pass
                return
        job.update(status="done", progress=1.0, finished=time.time())

    threading.Thread(target=run, daemon=True).start()
    return JOBS[job_id]

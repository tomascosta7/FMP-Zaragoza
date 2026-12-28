"""Tracking numbers on the player and team pages (built by src/universe/tracking_profiles.py).

The file is rebuilt in the background when the tracking or the hand labels change; meanwhile the last one is served.
Only the LF Endesa has tracked games, so the EuroLeague Women pages get nothing.
"""
from __future__ import annotations

import csv
import json
import subprocess
import sys
import threading
from functools import lru_cache
from pathlib import Path

from flask import Blueprint, jsonify, request

from analysis import comp_arg, photo_url, title  # noqa: E402  (also puts src/ on the path)
import media  # noqa: E402
import team_data as td  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "zaragoza_universe" / "season=2026-27" / "processed"
FILE = PROCESSED / "profiles.json"
IDS = ROOT / "data" / "processed" / "feb" / "player_ids.csv"
bp = Blueprint("tracking_profiles", __name__)
_busy = threading.Lock()


def _refresh() -> None:
    src = [*PROCESSED.glob("games/*/player_tracking.parquet"), *PROCESSED.glob("games/*/manual_labels.parquet"),
           ROOT / "src" / "universe" / "tracking_profiles.py"]
    if not src or (FILE.exists() and FILE.stat().st_mtime >= max(f.stat().st_mtime for f in src if f.exists())):
        return
    if not _busy.acquire(blocking=False):
        return

    def run():
        try:
            subprocess.run([sys.executable, str(ROOT / "src" / "universe" / "tracking_profiles.py")], cwd=ROOT)
        finally:
            _busy.release()
    threading.Thread(target=run, daemon=True).start()


@lru_cache(maxsize=2)
def _load(_mtime: float) -> dict:
    return json.loads(FILE.read_text())


def profiles() -> dict | None:
    _refresh()
    return _load(FILE.stat().st_mtime) if FILE.exists() else None


@lru_cache(maxsize=2)
def _licences(_mtime: float) -> tuple[dict, dict]:
    with IDS.open(encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r.get("conflict") != "True"]
    return {r["license"]: r["player_id"] for r in rows}, {r["player_id"]: r["license"] for r in rows}


def _person(pid, comp: str) -> dict:
    lic = _licences(IDS.stat().st_mtime)[1].get(str(pid))
    pl = td.load(comp)[3].drop_duplicates("license").set_index("license")
    if lic is None or lic not in pl.index:
        return {"license": None, "name": f"#{pid}", "photo": photo_url("", comp), "team": None}
    r = pl.loc[lic]
    return {"license": lic, "name": media.short_name(r["player"]), "photo": photo_url(lic, comp), "team": r["team"]}


def _with_people(rows: list[dict], comp: str) -> list[dict]:
    return [{**r, **_person(r["player_id"], comp)} for r in rows]


def _sample(p: dict) -> dict:
    per = lambda g: "+".join(f"Q{q}" for q in g["periods"])  # noqa: E731
    names = {g["game_id"]: g["label"] for g in p["games"]}
    return {"tracking": [{"label": g["label"], "periods": per(g)} for g in p["games"]],
            "screens": [{"label": names.get(g["game_id"], g["game_id"]), "periods": per(g), "possessions": g["possessions"]}
                        for g in p.get("labelled", [])]}


@bp.get("/api/analysis/tracking/player")
def player():
    comp, lic = comp_arg(), request.args.get("lic", "")
    p = profiles() if comp == "LF Endesa" else None
    pid = _licences(IDS.stat().st_mtime)[0].get(lic) if p else None
    d = p["players"].get(str(pid)) if p else None
    if not d or not (d.get("enough") or d.get("screens")):
        return jsonify(None)
    same = [v for v in p["players"].values() if v.get("enough")]
    ref = {k: [min(x), max(x), round(sum(x) / len(x), 1)] for k in ("m_per_min", "fast_kmh", "space_off_m", "gap_def_m")
           if (x := [v[k] for v in same if v.get(k) is not None])}
    return jsonify({**d, "matchups": _with_people(d.get("matchups", []), comp), "ref": ref, "ref_n": len(same),
                    "zones_def": p["zones"], "sample": _sample(p)})


@bp.get("/api/analysis/tracking/team")
def team():
    comp, name = comp_arg(), request.args.get("team", td.DEFAULT_TEAM)
    p = profiles() if comp == "LF Endesa" else None
    if not p:
        return jsonify(None)
    pl = td.load(comp)[3]
    tid = {str(t) for t in pl.loc[pl["team"] == name, "team_id"]}
    k = next((t for t in p["teams"] if t in tid), None)
    if k is None:
        return jsonify(None)
    d = p["teams"][k]
    other = next(((t, v) for t, v in p["teams"].items() if t != k), None) if len(p["teams"]) == 2 else None
    squad = [{"player_id": pid, **{c: v.get(c) for c in ("live_s", "m_per_min", "fast_kmh", "zones", "space_off_m", "gap_def_m")},
              "top": (_with_people(v["matchups"][:1], comp) or [None])[0]}
             for pid, v in p["players"].items() if v.get("enough") and str(v.get("team_id")) == k]
    sc = d.get("screens")
    return jsonify({**d, "screens": {**sc, "handlers": _with_people(sc["handlers"], comp)} if sc else None,
                    "squad": sorted(_with_people(squad, comp), key=lambda r: -r["live_s"]), "sample": _sample(p),
                    "opp": None if not other else {
                        "name": title(pl.loc[pl["team_id"].astype(str) == other[0], "team"].iloc[0]),
                        **{c: other[1].get(c) for c in ("area_off", "area_def", "gap_off", "m_per_min")}}})

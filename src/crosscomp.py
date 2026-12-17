"""Same player in both competitions: FIBA (EuroLeague Women) licence -> FEB player id.

FEB and FIBA use different ids, and FIBA spells names short ('M. ORTIZ' vs FEB 'M. ORTIZ VIVES').
A FIBA player is linked to a FEB player of the same club (same team slug, see media.TEAM_ALIASES)
whose name has the same initial + first surname. Only unique matches are kept, so a doubtful case
stays unlinked (no photo / bio) instead of showing the wrong person.
Used by media.py (photos) and player_bio.py (height, position, age...).
"""
from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FEB_PLAYERS = ROOT / "data" / "processed" / "feb" / "players.csv"
FIBA_PLAYERS = ROOT / "data" / "processed" / "fiba" / "players.csv"
FEB_IDS = ROOT / "data" / "processed" / "feb" / "player_ids.csv"


def _rows(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with p.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _mt(p: Path) -> float:
    return p.stat().st_mtime if p.exists() else 0.0


@lru_cache(maxsize=2)
def _map(_a: float, _b: float, _c: float) -> dict[str, str]:
    import media
    lic_to_pid = {r["license"]: r["player_id"] for r in _rows(FEB_IDS) if r.get("conflict") != "True"}
    index: dict[tuple, set] = {}
    for r in _rows(FEB_PLAYERS):
        key = (media.team_slug(r["team"]), media.player_slugs(r["player"])[-1])
        pid = lic_to_pid.get(r["license"])
        if pid:
            index.setdefault(key, set()).add(pid)
    out = {}
    for r in _rows(FIBA_PLAYERS):
        hits = index.get((media.team_slug(r["team"]), media.player_slugs(r["player"])[-1]), set())
        if len(hits) == 1:
            out[r["license"]] = next(iter(hits))
    return out


def feb_player_id_for_fiba(license) -> str | None:
    if license in (None, ""):
        return None
    return _map(_mt(FEB_PLAYERS), _mt(FIBA_PLAYERS), _mt(FEB_IDS)).get(str(license))

"""EuroLeague Women player bio (height, birth date, nationality) from the FIBA player pages, ONCE.

    python src/scrapers/fiba_player_bio.py             # players of the 12 competition teams
    python src/scrapers/fiba_player_bio.py --reparse   # re-read the saved pages (no internet)
    python src/scrapers/fiba_player_bio.py --force     # download again

Run it on the Mac (needs internet). Page: https://www.fiba.basketball/en/events/euroleague-women-26-27/
teams/<team slug>/<FIBA person id>  - its embedded data has a "playerInfos" block with heightCm,
birthDate and nationalities. The position comes from the game rosters we already have
(data/raw/fiba/<event>/<game>.json, most frequent value).
Outputs:
  data/raw/fiba/players/<person id>.json        the playerInfos block as served (re-parsed offline)
  data/processed/fiba/player_bio_fiba.csv       one row per player, with source URL, date and status
src/player_bio.py uses it after the manual file and the FEB pages. Missing values stay empty, never zero.
Source to cite: FIBA (fiba.basketball), EuroLeague Women 2026-27.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "src"))
from fiba_scraper import BASE, EVENT, fetch, payload, value_after  # noqa: E402  (same client and parser)
import media  # noqa: E402
import team_data as td  # noqa: E402

RAW = ROOT / "data" / "raw" / "fiba" / EVENT
RAW_PLAYERS = ROOT / "data" / "raw" / "fiba" / "players"
OUT = ROOT / "data" / "processed" / "fiba" / "player_bio_fiba.csv"
COLS = ["license", "player", "team", "position", "height_cm", "birth_date", "nationalities", "source_url",
        "fetched_at", "status"]
PAUSE_S = 2


def team_slugs() -> dict[str, str]:
    """FIBA club id -> slug of its team page, read from the teams page; fallback: slug of the name."""
    try:
        f = payload(fetch(f"{BASE}/teams"))
        return {m.group(1): m.group(2) for m in re.finditer(r'"organisationId":(\d+),"slug":"([a-z0-9-]+)"', f)}
    except Exception as e:  # noqa: BLE001
        print(f"teams page not read ({e}); using names for the team slugs")
        return {}


def positions() -> dict[str, str]:
    seen: dict[str, Counter] = {}
    for f in RAW.glob("*.json"):
        if not f.stem.isdigit():
            continue
        d = json.loads(f.read_text())
        for k in ("playersTeamA", "playersTeamB"):
            for p in d.get(k) or []:
                if p.get("position"):
                    seen.setdefault(str(p["personId"]), Counter())[p["position"]] += 1
    return {pid: c.most_common(1)[0][0] for pid, c in seen.items()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--reparse", action="store_true", help="only re-read data/raw/fiba/players (no internet)")
    a = ap.parse_args()

    comp = "EuroLeague Women"
    players = td.load(comp)[3].drop_duplicates("license")          # 12 competition teams only
    team_ids = td.load(comp)[1].drop_duplicates("team").set_index("team")["team_id"].astype(str).to_dict()
    pos = positions()
    slugs = {} if a.reparse else team_slugs()
    RAW_PLAYERS.mkdir(parents=True, exist_ok=True)
    rows = []
    todo = list(players.itertuples())
    print(f"{len(todo)} players of {players['team'].nunique()} teams")
    for i, p in enumerate(todo, 1):
        lic, cache = str(p.license), RAW_PLAYERS / f"{p.license}.json"
        tslug = slugs.get(team_ids.get(p.team, ""), media.slug(p.team))
        url = f"{BASE}/teams/{tslug}/{lic}"
        rec = {"license": lic, "player": p.player, "team": p.team, "position": pos.get(lic, ""),
               "source_url": url, "fetched_at": "", "status": ""}
        info = json.loads(cache.read_text()) if cache.exists() else None
        if (info is None or a.force) and not a.reparse:
            try:
                info = value_after(payload(fetch(url)), '"playerInfos":', dict, lambda v: "birthDate" in v)
                if info:
                    cache.write_text(json.dumps(info, ensure_ascii=False))
                rec["fetched_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            except Exception as e:  # noqa: BLE001
                rec["status"] = f"error: {type(e).__name__}: {e}"[:200]
            time.sleep(PAUSE_S)
        if info:
            rec.update(height_cm=info.get("heightCm") or "", birth_date=(info.get("birthDate") or "")[:10],
                       nationalities="/".join(info.get("nationalities") or []), status="ok")
        elif not rec["status"]:
            rec["status"] = "not_found"
        rows.append(rec)
        print(f"  [{i}/{len(todo)}] {rec['status'][:10]:10s} {p.team[:24]:24s} {p.player:26s} "
              f"{rec.get('position', '')} {rec.get('height_cm', '')} {rec.get('birth_date', '')}")
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    st = Counter(r["status"].split(":")[0] for r in rows)
    print("done: " + ", ".join(f"{k} {v}" for k, v in st.items()) + f" -> {OUT.relative_to(ROOT)}")
    return 0 if not st.get("error") else 2


if __name__ == "__main__":
    sys.exit(main())

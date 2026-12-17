"""EuroLeague Women player photos and team crests from FIBA, downloaded ONCE into assets/.

    python src/scrapers/fiba_photos.py            # the 16 teams of the competition (not the qualifiers)
    python src/scrapers/fiba_photos.py --dry-run  # only list what would be downloaded
    python src/scrapers/fiba_photos.py --force    # download again

Run it on the Mac (needs internet). FIBA serves its images from fixed addresses built from its own ids,
the same ids we already have in data/processed/fiba (no page scraping needed):
  player photo : https://assets.fiba.basketball/image/upload/<size>/.headshot--person_<FIBA person id>--competition_209127
  team crest   : https://assets.fiba.basketball/image/upload/<size>/.logoflag--light--organisation_<FIBA club id>.webp
A player with no photo answers 404 (no generic silhouette), so nothing wrong is ever saved.
Teams: only those of the First Round groups (A-D), i.e. not the teams knocked out in the qualifiers.
Players that already have a photo (e.g. LF Endesa photos of Zaragoza, Valencia) are skipped.
Outputs:
  assets/players/<team slug>/<full name slug>.jpg   (same convention as photos added by hand)
  assets/teams/<team slug>.png
  assets/players/fiba_photos_manifest.csv           provenance + status of every image
Source to cite: FIBA (fiba.basketball), EuroLeague Women 2026-27.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import media  # noqa: E402

DATA = ROOT / "data" / "processed" / "fiba"
COMP_ID = "209127"  # EuroLeague Women 2026-27 on fiba.basketball
BASE = "https://assets.fiba.basketball/image/upload/"
PHOTO_URL = BASE + "w_400,h_400,c_fill,g_face/q_auto/f_jpg/.headshot--person_{pid}--competition_" + COMP_ID
CREST_URL = BASE + "w_400/f_png/.logoflag--light--organisation_{oid}.webp"
MANIFEST = media.ASSETS / "players" / "fiba_photos_manifest.csv"
COLS = ["kind", "fiba_id", "name", "team", "file", "source_url", "fetched_at", "bytes", "sha1", "status"]
UA = "Mozilla/5.0 (FMP Sports Analytics - student project; one-off image download)"
PAUSE_S = 0.7

try:  # macOS python often lacks CA certificates; truststore uses the system keychain
    import truststore
    truststore.inject_into_ssl()
except Exception:
    pass


def get(url: str) -> tuple[bytes | None, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://www.fiba.basketball/"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read(), "ok"
    except urllib.error.HTTPError as e:
        return None, "no_photo" if e.code == 404 else f"error: HTTP {e.code}"
    except Exception as e:  # noqa: BLE001
        return None, f"error: {type(e).__name__}: {e}"[:200]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    with (DATA / "calendar.csv").open() as fh:
        cal = [r for r in csv.DictReader(fh) if r.get("phase_code") == "RS-FR"]
    teams = {r["home_id"]: r["home"] for r in cal} | {r["away_id"]: r["away"] for r in cal}
    with (DATA / "players.csv").open() as fh:
        players = [r for r in csv.DictReader(fh) if r["team_id"] in teams]

    todo = []
    for oid, team in sorted(teams.items(), key=lambda kv: kv[1]):
        slug = media.team_slug(team)
        if a.force or not media._find(media.ASSETS / "teams", [slug]):
            todo.append(("crest", oid, team, team, media.ASSETS / "teams" / f"{slug}.png", CREST_URL.format(oid=oid)))
    for p in sorted(players, key=lambda r: (r["team"], r["player"])):
        if not a.force and media.has_player_photo(p["player"], p["team"], p["license"]):
            continue
        out = media.ASSETS / "players" / media.team_slug(p["team"]) / f"{media.player_slugs(p['player'])[0]}.jpg"
        todo.append(("photo", p["license"], p["player"], p["team"], out, PHOTO_URL.format(pid=p["license"])))

    n_cr = sum(t[0] == "crest" for t in todo)
    print(f"{len(teams)} teams, {len(players)} players | to download: {n_cr} crests, {len(todo) - n_cr} photos")
    if a.dry_run:
        for kind, fid, name, team, out, url in todo:
            print(f"  {kind:5s} {team[:28]:28s} {name:28s} -> {out.relative_to(media.ASSETS)}")
        return 0

    old = {}
    if MANIFEST.exists():
        with MANIFEST.open() as fh:
            old = {(r["kind"], r["fiba_id"]): r for r in csv.DictReader(fh)}
    counts: dict[str, int] = {}
    for i, (kind, fid, name, team, out, url) in enumerate(todo, 1):
        data, status = get(url)
        rec = {"kind": kind, "fiba_id": fid, "name": name, "team": team, "file": "", "source_url": url,
               "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "bytes": 0, "sha1": "",
               "status": status}
        if data:
            if len(data) < 1500:
                rec["status"] = "not_an_image"
            else:
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)
                rec.update(file=str(out.relative_to(media.ASSETS)), bytes=len(data), sha1=hashlib.sha1(data).hexdigest())
        counts[f"{kind} {rec['status'].split(':')[0]}"] = counts.get(f"{kind} {rec['status'].split(':')[0]}", 0) + 1
        print(f"  [{i}/{len(todo)}] {kind:5s} {rec['status']:10.10s} {team[:26]:26s} {name}")
        old[(kind, fid)] = rec
        time.sleep(PAUSE_S)
    with MANIFEST.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        w.writerows(sorted(old.values(), key=lambda r: (r["kind"], r["team"], r["name"])))
    print("done: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) + f"  -> {MANIFEST.relative_to(ROOT)}")
    print("Next: python src/assets_checklist.py   (then restart the app)")
    return 0 if not any(k.endswith("error") for k in counts) else 2


if __name__ == "__main__":
    sys.exit(main())

"""Download FEB player photos ONCE into assets/players/ (the apps never call FEB).

    python3 src/scrapers/feb_player_photos.py                      # every player in data/raw/feb
    python3 src/scrapers/feb_player_photos.py --team 1008630       # one team (Casademont Zaragoza)
    python3 src/scrapers/feb_player_photos.py --team 1008630 --team-page   # + full roster from the FEB team page
    python3 src/scrapers/feb_player_photos.py --dry-run            # list what would be downloaded
    python3 src/scrapers/feb_player_photos.py --team-page --crests # all teams: photos + rosters + team crests

Run it on the Mac (needs internet). Sources:
  * data/raw/feb/<game>/BoxScore.json  -> FEB player id, name, shirt number, team, photo URL (field "logo")
  * data/raw/feb/<game>/KeyFacts.json  -> play-by-play idPlayer <-> idLicense (crosswalk, IDs only)
  * optional: https://www.feb.es/competiciones/equipo/<team_id> (players with no game yet)
Outputs:
  assets/players/<team slug>/<FEB player id>.jpg   (or .png, as served)
  assets/players/photos_manifest.csv               provenance + status of every photo
  data/processed/feb/player_ids.csv                license <-> FEB player id crosswalk
  assets/teams/<team slug>.png|jpg                 team crest (--crests), from the box score "logo" of each team
  assets/teams/crests_manifest.csv                 provenance of every crest
Rules: one request per photo, a pause between requests, existing files are skipped (use --force),
FEB's generic silhouette (same image for several players) is not saved.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import media  # noqa: E402

RAW = ROOT / "data" / "raw" / "feb"
PLAYERS_DIR = media.ASSETS / "players"
MANIFEST = PLAYERS_DIR / "photos_manifest.csv"
CROSSWALK = ROOT / "data" / "processed" / "feb" / "player_ids.csv"
PHOTO_URL = "https://imagenes.feb.es/Foto.aspx?c={pid}"
TEAM_URL = "https://www.feb.es/competiciones/equipo/{team_id}"
UA = "Mozilla/5.0 (FMP Sports Analytics - student project; one-off photo download)"
PAUSE_S = 1.0
MIN_BYTES = 1500
MANIFEST_COLS = ["player_id", "license", "player_name", "jersey", "team_id", "team", "file", "source_url",
                 "fetched_at", "bytes", "sha1", "status"]

try:  # macOS python often lacks CA certificates; truststore uses the system keychain
    import truststore
    truststore.inject_into_ssl()
except Exception:
    pass


def _json(p: Path):
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


# ---------------------------------------------------------------- what is known locally
def players_from_raw() -> dict[str, dict]:
    """FEB player id -> {name, jersey, team_id, team, url} from every downloaded box score."""
    out: dict[str, dict] = {}
    for f in sorted(RAW.glob("*/BoxScore.json")):
        d = _json(f) or {}
        for t in ((d.get("BOXSCORE") or {}).get("TEAM") or []):
            for p in t.get("PLAYER") or []:
                pid = str(p.get("id") or "").strip()
                if not pid:
                    continue
                out[pid] = {"player_id": pid, "player_name": p.get("name", ""), "jersey": str(p.get("no") or ""),
                            "team_id": str(t.get("id") or ""), "team": t.get("name", ""),
                            "url": p.get("logo") or PHOTO_URL.format(pid=pid), "from": "boxscore"}
    return out


def crosswalk_from_raw() -> list[dict]:
    """license <-> FEB player id pairs seen in the play-by-play (idLicense / idPlayer on the same line)."""
    seen: Counter = Counter()
    team: dict[tuple, str] = {}
    for f in sorted(RAW.glob("*/KeyFacts.json")):
        d = _json(f) or {}
        for ln in ((d.get("PLAYBYPLAY") or {}).get("LINES") or []):
            pid, lic = ln.get("idPlayer"), ln.get("idLicense")
            if pid and lic:
                k = (str(lic), str(pid))
                seen[k] += 1
                team[k] = str(ln.get("idTeam") or "")
    rows = [{"license": l, "player_id": p, "team_id": team[(l, p)], "lines": n} for (l, p), n in seen.items()]
    # A licence belongs to one person. One person can hold several licences (a new one per team
    # after a mid-season transfer), so only a licence pointing at two player ids is a conflict.
    by_l = defaultdict(set)
    for r in rows:
        by_l[r["license"]].add(r["player_id"])
    for r in rows:
        r["conflict"] = len(by_l[r["license"]]) > 1
    return sorted(rows, key=lambda r: (r["team_id"], r["license"]))


def write_crosswalk(rows: list[dict]) -> None:
    CROSSWALK.parent.mkdir(parents=True, exist_ok=True)
    with CROSSWALK.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["license", "player_id", "team_id", "lines", "conflict"])
        w.writeheader()
        w.writerows(rows)
    bad = sum(r["conflict"] for r in rows)
    print(f"crosswalk: {len(rows)} licence<->player id pairs -> {CROSSWALK.relative_to(ROOT)}"
          + (f"  ({bad} CONFLICTS, check them)" if bad else ""))


# ---------------------------------------------------------------- network
def get(url: str, timeout: int = 30) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://www.feb.es/"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "")


def players_from_team_page(team_id: str, known: dict) -> dict[str, dict]:
    """Roster from the FEB team page: links Jugador.aspx?i=<team>&c=<player id>."""
    html = get(TEAM_URL.format(team_id=team_id))[0].decode("utf-8", "replace")
    team_name = next((v["team"] for v in known.values() if v["team_id"] == team_id), "")
    out = {}
    for m in re.finditer(r'Jugador\.aspx\?i=\d+&(?:amp;)?c=(\d+)[^>]*>\s*(?:<[^>]+>\s*)*([^<]{2,80}?)\s*<', html):
        pid, name = m.group(1), re.sub(r"\s+", " ", m.group(2)).strip()
        if pid in out or not re.search(r"[A-Za-zÀ-ÿ]", name):
            continue
        out[pid] = {"player_id": pid, "player_name": name, "jersey": "", "team_id": team_id, "team": team_name,
                    "url": PHOTO_URL.format(pid=pid), "from": "team_page"}
    print(f"team page {team_id}: {len(out)} players found")
    if not out:
        print("  (no player links found: the page layout may have changed; box-score players are still used)")
    return out


def _ext(data: bytes, ctype: str) -> str | None:
    if data[:3] == b"\xff\xd8\xff" or "jpeg" in ctype:
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n" or "png" in ctype:
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


# ---------------------------------------------------------------- team crests
CRESTS_DIR = media.ASSETS / "teams"
CRESTS_MANIFEST = CRESTS_DIR / "crests_manifest.csv"


def teams_from_raw() -> dict[str, dict]:
    """FEB team id -> {team, url} from the header of every downloaded box score."""
    out = {}
    for f in sorted(RAW.glob("*/BoxScore.json")):
        for t in (((_json(f) or {}).get("HEADER") or {}).get("TEAM") or []):
            tid = str(t.get("id") or "")
            if tid and t.get("logo"):
                out[tid] = {"team_id": tid, "team": t.get("name", ""), "url": t["logo"]}
    return out


def download_crests(teams: set[str], force: bool, dry: bool) -> None:
    CRESTS_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for tid, v in sorted(teams_from_raw().items(), key=lambda kv: kv[1]["team"]):
        if teams and tid not in teams:
            continue
        slug = media.team_slug(v["team"])
        if not force and media._find(CRESTS_DIR, [slug]):
            continue
        if dry:
            print(f"  crest {v['team']:32s} {v['url']}")
            continue
        rec = {**v, "file": "", "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        try:
            data, ctype = get(v["url"])
            ext = _ext(data, ctype)
            if ext and len(data) >= 500:
                (CRESTS_DIR / f"{slug}{ext}").write_bytes(data)
                rec.update(file=f"teams/{slug}{ext}", bytes=len(data), sha1=hashlib.sha1(data).hexdigest(), status="ok")
            else:
                rec.update(bytes=len(data), status="not_an_image")
        except Exception as e:  # noqa: BLE001
            rec.update(status=f"error: {type(e).__name__}: {e}"[:200])
        print(f"  crest {rec['status']:12.12s} {v['team']}")
        rows.append(rec)
        time.sleep(PAUSE_S)
    if rows:
        old = []
        if CRESTS_MANIFEST.exists():
            with CRESTS_MANIFEST.open() as fh:
                old = [r for r in csv.DictReader(fh) if r["team_id"] not in {x["team_id"] for x in rows}]
        cols = ["team_id", "team", "file", "url", "fetched_at", "bytes", "sha1", "status"]
        with CRESTS_MANIFEST.open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(old + rows)
    print(f"crests: {sum(r['status'] == 'ok' for r in rows)} downloaded" + ("" if rows else " (all present)"))


# ---------------------------------------------------------------- main
def load_manifest() -> dict[str, dict]:
    if not MANIFEST.exists():
        return {}
    with MANIFEST.open() as fh:
        return {r["player_id"]: r for r in csv.DictReader(fh)}


def save_manifest(rows: dict[str, dict]) -> None:
    with MANIFEST.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=MANIFEST_COLS, extrasaction="ignore")
        w.writeheader()
        for r in sorted(rows.values(), key=lambda r: (r.get("team", ""), r.get("jersey", "").zfill(3))):
            w.writerow(r)


def existing_file(team: str, pid: str) -> Path | None:
    return media.feb_photo_file(pid)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--team", action="append", help="FEB team id (repeatable); default: all teams in data/raw/feb")
    ap.add_argument("--team-page", action="store_true", help="also read the FEB team page of each --team")
    ap.add_argument("--force", action="store_true", help="download again even if the file exists")
    ap.add_argument("--dry-run", action="store_true", help="only list what would be downloaded")
    ap.add_argument("--crests", action="store_true", help="also download the team crests to assets/teams/")
    a = ap.parse_args()

    xw = crosswalk_from_raw()
    write_crosswalk(xw)
    lic_of = {r["player_id"]: r["license"] for r in xw if not r["conflict"]}

    known = players_from_raw()
    teams = set(a.team or [])
    if a.crests:
        download_crests(teams, a.force, a.dry_run)
    if a.team_page and not teams:  # every LF Endesa team
        teams_pages = sorted(teams_from_raw())
    else:
        teams_pages = sorted(teams)
    todo = {k: v for k, v in known.items() if not teams or v["team_id"] in teams}
    if a.team_page:
        for t in teams_pages:
            for pid, v in players_from_team_page(t, known).items():
                todo.setdefault(pid, v)
                time.sleep(PAUSE_S)
    if not todo:
        print("No players found. Run the FEB scraper first (data/raw/feb) or check --team.")
        return 1

    manifest = load_manifest()
    queue = []
    for pid, v in sorted(todo.items(), key=lambda kv: (kv[1]["team"], kv[1]["jersey"].zfill(3))):
        f = existing_file(v["team"], pid)
        prev = manifest.get(pid, {})
        if not a.force and (f or prev.get("status") == "feb_placeholder"):
            continue
        queue.append(v)
    print(f"{len(todo)} players, {len(todo) - len(queue)} already done, {len(queue)} to download")
    if a.dry_run:
        for v in queue:
            print(f"  {v['team'][:28]:28s} #{v['jersey']:>3s} {v['player_name']:32s} {v['url']}")
        return 0

    # download everything to memory first, so FEB's generic silhouette can be recognised
    got = []
    for i, v in enumerate(queue, 1):
        url = v["url"] if v["url"].lower().startswith("https://imagenes.feb.es/") else PHOTO_URL.format(pid=v["player_id"])
        rec = {**v, "license": lic_of.get(v["player_id"], ""), "source_url": url,
               "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        try:
            data, ctype = get(url)
            rec["data"], rec["ext"] = data, _ext(data, ctype)
            rec["bytes"], rec["sha1"] = len(data), hashlib.sha1(data).hexdigest()
            rec["status"] = "ok" if rec["ext"] and len(data) >= MIN_BYTES else "not_an_image"
        except Exception as e:  # noqa: BLE001
            rec.update(bytes=0, sha1="", status=f"error: {type(e).__name__}: {e}"[:200])
        print(f"  [{i}/{len(queue)}] {rec['status']:12.12s} {v['team'][:24]:24s} {v['player_name']}")
        got.append(rec)
        time.sleep(PAUSE_S)

    known_sha = Counter(r.get("sha1") for r in manifest.values() if r.get("sha1"))
    known_sha.update(r["sha1"] for r in got if r.get("sha1"))
    for r in got:
        if r["status"] == "ok" and known_sha[r["sha1"]] >= 3:
            r["status"] = "feb_placeholder"  # same picture for 3+ players = FEB's default silhouette
        if r["status"] == "ok":
            folder = PLAYERS_DIR / media.team_slug(r["team"])
            folder.mkdir(parents=True, exist_ok=True)
            out = folder / f"{r['player_id']}{r['ext']}"
            out.write_bytes(r["data"])
            r["file"] = str(out.relative_to(media.ASSETS))
        r.pop("data", None)
        manifest[r["player_id"]] = r
    save_manifest(manifest)

    st = Counter(r["status"].split(":")[0] for r in got)
    print("done: " + ", ".join(f"{k} {n}" for k, n in st.items()) + f"  -> {MANIFEST}")
    print("Next: python3 src/assets_checklist.py   (updates assets/checklist.csv)")
    return 0 if not st.get("error") else 2


if __name__ == "__main__":
    sys.exit(main())

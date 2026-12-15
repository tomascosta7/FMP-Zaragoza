"""Download FEB player bio pages ONCE and keep position, height, weight, birth date and nationality.

    python3 src/scrapers/feb_player_bio.py --team 1008630     # one team (Casademont Zaragoza)
    python3 src/scrapers/feb_player_bio.py                    # every player in data/raw/feb
    python3 src/scrapers/feb_player_bio.py --reparse          # re-read the saved pages (no internet)

Run it on the Mac (needs internet). Page: https://www.feb.es/competiciones/Jugador.aspx?i=<team id>&c=<player id>
(the player id is the same FEB id used for photos and in the universe).
Outputs:
  data/raw/feb/players/<player id>.html        original page (kept so it can be re-parsed offline)
  data/processed/feb/player_bio_feb.csv         one row per player, with source URL, date and status
Missing values stay empty (FEB often shows "- Kg"): never zero. Your manual file data/manual/player_bio.csv
wins over this one when both have a value (see src/player_bio.py).
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from feb_player_photos import PAUSE_S, get, players_from_raw  # noqa: E402  (same source list and HTTP client)

RAW_PAGES = ROOT / "data" / "raw" / "feb" / "players"
OUT = ROOT / "data" / "processed" / "feb" / "player_bio_feb.csv"
PAGE_URL = "https://www.feb.es/competiciones/Jugador.aspx?i={team_id}&c={pid}"
COLS = ["player_id", "team_id", "player_name", "full_name", "position_feb", "height_cm", "weight_kg",
        "birth_date", "birth_place", "nationality_feb", "source_url", "fetched_at", "status"]
LABELS = {  # label on the FEB page -> field
    "jugador": "full_name", "jugadora": "full_name", "puesto": "position_feb", "posicion": "position_feb",
    "altura": "height", "peso": "weight", "fecha nacimiento": "birth", "fecha de nacimiento": "birth",
    "nacionalidad": "nationality_feb",
}


class _Text(HTMLParser):
    """HTML -> list of visible text chunks (scripts and styles skipped)."""

    def __init__(self):
        super().__init__()
        self.chunks: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        t = re.sub(r"\s+", " ", unescape(data)).strip()
        if t and not self._skip:
            self.chunks.append(t)


def _norm(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[\s:]+", " ", s).strip()


def parse(html: str) -> dict:
    """Label/value pairs from the page text. Accepts 'Altura: 183 cm' in one chunk or label and value apart."""
    p = _Text()
    p.feed(html)
    ch, raw = p.chunks, {}
    for i, c in enumerate(ch):
        label, _, rest = c.partition(":")
        key = LABELS.get(_norm(label))
        if not key or key in raw:
            continue
        val = rest.strip() or (ch[i + 1] if i + 1 < len(ch) else "")
        if _norm(val.split(":")[0]) in LABELS:  # next chunk is another label -> empty value
            val = ""
        raw[key] = val.strip()
    out = {k: "" for k in ("full_name", "position_feb", "height_cm", "weight_kg", "birth_date", "birth_place",
                            "nationality_feb")}
    if raw.get("full_name"):
        last, _, first = raw["full_name"].partition(",")  # 'ORTIZ VIVES, MARIONA'
        out["full_name"] = f"{first.strip()} {last.strip()}".strip() if first else raw["full_name"]
    out["position_feb"] = raw.get("position_feb", "")
    m = re.search(r"(\d{3})", raw.get("height", ""))  # cm; '- cm' -> empty
    out["height_cm"] = m.group(1) if m and 140 <= int(m.group(1)) <= 230 else ""
    m = re.search(r"(\d{2,3})", raw.get("weight", ""))
    out["weight_kg"] = m.group(1) if m and 40 <= int(m.group(1)) <= 140 else ""
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})\s*(.*)", raw.get("birth", ""))
    if m:
        out["birth_date"] = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
        out["birth_place"] = m.group(4).strip()
    out["nationality_feb"] = raw.get("nationality_feb", "")
    return out


def load_existing() -> dict[str, dict]:
    if not OUT.exists():
        return {}
    with OUT.open() as fh:
        return {r["player_id"]: r for r in csv.DictReader(fh)}


def save(rows: dict[str, dict]) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        for r in sorted(rows.values(), key=lambda r: (r["team_id"], r["player_name"])):
            w.writerow(r)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--team", action="append", help="FEB team id (repeatable); default: all teams in data/raw/feb")
    ap.add_argument("--force", action="store_true", help="download again even if the page was saved")
    ap.add_argument("--reparse", action="store_true", help="only re-read saved pages (no internet)")
    ap.add_argument("--dry-run", action="store_true", help="only list what would be downloaded")
    a = ap.parse_args()

    known = players_from_raw()
    teams = set(a.team or [])
    todo = {k: v for k, v in known.items() if not teams or v["team_id"] in teams}
    rows = load_existing()
    RAW_PAGES.mkdir(parents=True, exist_ok=True)
    queue = [v for pid, v in sorted(todo.items(), key=lambda kv: (kv[1]["team"], kv[1]["jersey"].zfill(3)))
             if a.force or a.reparse or not (RAW_PAGES / f"{pid}.html").exists()
             or rows.get(pid, {}).get("status") != "ok"]
    if a.reparse:
        queue = [v for v in queue if (RAW_PAGES / f"{v['player_id']}.html").exists()]
    print(f"{len(todo)} players, {len(todo) - len(queue)} already done, {len(queue)} to "
          + ("re-read" if a.reparse else "download"))
    if a.dry_run:
        for v in queue:
            print(f"  {v['team'][:28]:28s} #{v['jersey']:>3s} {v['player_name']:28s} "
                  + PAGE_URL.format(team_id=v["team_id"], pid=v["player_id"]))
        return 0

    errors = 0
    for i, v in enumerate(queue, 1):
        pid = v["player_id"]
        url = PAGE_URL.format(team_id=v["team_id"], pid=pid)
        page = RAW_PAGES / f"{pid}.html"
        rec = {"player_id": pid, "team_id": v["team_id"], "player_name": v["player_name"], "source_url": url}
        try:
            if a.reparse:
                html = page.read_text(encoding="utf-8", errors="replace")
                rec["fetched_at"] = rows.get(pid, {}).get("fetched_at") or datetime.fromtimestamp(
                    page.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
            else:
                html = get(url)[0].decode("utf-8", "replace")
                page.write_text(html, encoding="utf-8")
                rec["fetched_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                time.sleep(PAUSE_S)
            bio = parse(html)
            rec.update(bio)
            found = [k for k in ("position_feb", "height_cm", "birth_date", "nationality_feb") if bio[k]]
            rec["status"] = "ok" if found else "no_fields_found"
        except Exception as e:  # noqa: BLE001
            rec.update(status=f"error: {type(e).__name__}: {e}"[:200], fetched_at="")
            errors += 1
        rows[pid] = {**rows.get(pid, {}), **rec}
        print(f"  [{i}/{len(queue)}] {rec['status'][:16]:16s} {v['player_name']:26s} "
              f"{rec.get('position_feb', '')[:10]:10s} {rec.get('height_cm', '') or '–':>3s} cm  "
              f"{rec.get('birth_date', '')}  {rec.get('nationality_feb', '')}")
    save(rows)
    print(f"-> {OUT}")
    if any(r.get("status") == "no_fields_found" for r in rows.values()):
        print("Some pages had no bio fields: the FEB layout may have changed. Send one saved page from "
              "data/raw/feb/players/ to check the parser.")
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

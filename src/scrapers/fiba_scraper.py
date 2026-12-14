"""
FIBA scraper (EuroLeague Women).

The public game pages of fiba.basketball carry their data inside the HTML (Next.js payload):
the schedule, the play-by-play with shot x/y, and the rosters. This script downloads the
pages, exactly as a visitor's browser would, and keeps only that data.

Output: data/raw/fiba/<season>/games.json          (whole schedule)
        data/raw/fiba/<season>/<game_id>.json      (game + playByPlay + rosters, played games only)

Usage (from the project folder, on your own computer):
    python src/scrapers/fiba_scraper.py                 # every played game not downloaded yet
    python src/scrapers/fiba_scraper.py --force         # download again
    python src/scrapers/fiba_scraper.py 135152 135158   # specific games
"""
import argparse
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

# Use the computer's own certificate store (macOS Keychain / Windows), like a browser does.
# Python from python.org does not, which gives CERTIFICATE_VERIFY_FAILED.
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    print("Tip: if you get CERTIFICATE_VERIFY_FAILED, run:  python3 -m pip install truststore")

ROOT = Path(__file__).resolve().parents[2]
EVENT = "euroleague-women-26-27"
BASE = f"https://www.fiba.basketball/en/events/{EVENT}"
RAW_DIR = ROOT / "data" / "raw" / "fiba" / EVENT
PAUSE_S = 3  # be polite with the server
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
PUSH_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8")


def payload(html: str) -> str:
    """Joins the Next.js flight payload chunks embedded in the page."""
    parts = []
    for m in PUSH_RE.finditer(html):
        try:
            parts.append(json.loads(m.group(1)))
        except json.JSONDecodeError:
            pass
    return "".join(parts)


def value_after(text: str, marker: str, kind=(list, dict), check=None):
    """First JSON value of the right type right after `marker` (e.g. '"games":').

    The same key can appear several times in the page (e.g. "games" is also a menu label),
    so every occurrence is tried until one decodes to a list/dict that passes `check`.
    """
    dec = json.JSONDecoder()
    i = text.find(marker)
    while i >= 0:
        j = i + len(marker)
        if j < len(text) and text[j] in "[{":
            try:
                val, _ = dec.raw_decode(text, j)
                if isinstance(val, kind) and (check is None or check(val)):
                    return val
            except json.JSONDecodeError:
                pass
        i = text.find(marker, i + 1)
    return None


def game_slug(g: dict) -> str:
    return f"{g['gameId']}-{g['teamA']['code']}-{g['teamB']['code']}"


def is_played(g: dict) -> bool:
    return g.get("statusCode") == "VALID" and g.get("liveGameStatus") == 999 and g.get("teamA") and g.get("teamB")


def get_schedule() -> list:
    games = value_after(payload(fetch(f"{BASE}/games")), '"games":', list,
                        lambda v: bool(v) and isinstance(v[0], dict) and "gameId" in v[0])
    if not games:
        sys.exit("Could not find the schedule in the games page (the site may have changed).")
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    (RAW_DIR / "games.json").write_text(json.dumps(games, ensure_ascii=False, indent=1))
    return games


def get_game(g: dict) -> dict:
    f = payload(fetch(f"{BASE}/games/{game_slug(g)}"))
    pbp = value_after(f, '"playByPlay":', dict, lambda v: "items" in v)
    if not isinstance(pbp, dict) or "items" not in pbp:
        raise ValueError("no play-by-play in the page")
    return {"game": g, "playByPlay": pbp,
            "playersTeamA": value_after(f, '"playersTeamA":', list) or [],
            "playersTeamB": value_after(f, '"playersTeamB":', list) or []}


def main() -> None:
    ap = argparse.ArgumentParser(description="Download EuroLeague Women games from fiba.basketball")
    ap.add_argument("game_ids", nargs="*", type=int)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    games = get_schedule()
    played = [g for g in games if is_played(g)]
    todo = [g for g in played if (not args.game_ids or g["gameId"] in args.game_ids)]
    print(f"{len(games)} games in the schedule, {len(played)} played, {len(todo)} selected")

    ok = skipped = failed = 0
    for g in todo:
        out = RAW_DIR / f"{g['gameId']}.json"
        if out.exists() and not args.force:
            skipped += 1
            continue
        try:
            data = get_game(g)
            out.write_text(json.dumps(data, ensure_ascii=False))
            n = sum(len(q["items"]) for q in data["playByPlay"]["items"].values())
            print(f"  {game_slug(g):24s} {g['teamAScore']}-{g['teamBScore']}  {n} events")
            ok += 1
        except Exception as e:  # noqa: BLE001
            print(f"  {game_slug(g):24s} FAILED: {e}")
            failed += 1
        time.sleep(PAUSE_S)
    print(f"done: {ok} downloaded, {skipped} already there, {failed} failed -> {RAW_DIR.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

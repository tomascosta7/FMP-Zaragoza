"""
LF Endesa calendar + data update.

1. Reads the public season calendar (all rounds, one page) and saves
   data/processed/feb/calendar_<season>.csv  (round, date, game_id, teams, score, played)
2. Optionally downloads the raw data of a team's played games (and the last N
   games of each of its opponents) with feb_scraper, and converts them to CSV.

Usage:
    python src/scrapers/feb_calendar.py                                   # calendar only
    python src/scrapers/feb_calendar.py --team ZARAGOZA --download        # + Zaragoza's games
    python src/scrapers/feb_calendar.py --team ZARAGOZA --download --opponents-last 5
    python src/scrapers/feb_calendar.py --all-played                      # every played game
"""
import argparse
import asyncio
import re
import sys
from pathlib import Path

import pandas as pd
from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import feb_scraper  # noqa: E402
import parse_feb  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "data" / "processed" / "feb"
CAL_URL = "https://baloncestoenvivo.feb.es/calendario/lfendesa/4/{season}"

EXTRACT_JS = r"""
() => {
  const out = [];
  document.querySelectorAll('h1.titulo-modulo').forEach(h => {
    const m = h.innerText.match(/JORNADA\s+(\d+)\s+(\d{2}\/\d{2}\/\d{4})/i);
    if (!m) return;
    let el = h.nextElementSibling;
    while (el && el.tagName !== 'TABLE' && !el.querySelector?.('table')) el = el.nextElementSibling;
    const tbl = el && (el.tagName === 'TABLE' ? el : el.querySelector('table'));
    if (!tbl) return;
    tbl.querySelectorAll('tr').forEach(tr => {
      const game = tr.querySelector('a[href*="Partido"]');
      if (!game || tr.cells.length < 3) return;
      const teams = [...tr.querySelectorAll('a[href*="Equipo"]')];
      const id = href => ((href || '').match(/\d{6,}/) || [null])[0];
      out.push({
        round: +m[1], round_date: m[2],
        game_id: id(game.getAttribute('href')),
        home: tr.cells[0].innerText.trim(), home_id: id(teams[0]?.getAttribute('href')),
        result_raw: tr.cells[1].innerText.replace(/\s+/g, ' ').trim(),
        away: tr.cells[2].innerText.trim(), away_id: id(teams[1]?.getAttribute('href')),
      });
    });
  });
  return out;
}
"""


async def read_calendar(season: int) -> pd.DataFrame:
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(locale="es-ES")
        await page.goto(CAL_URL.format(season=season), wait_until="networkidle", timeout=60000)
        rows = await page.evaluate(EXTRACT_JS)
        await browser.close()
    df = pd.DataFrame(rows)
    if df.empty:
        raise SystemExit("No games found on the calendar page — the page layout may have changed.")
    score = df["result_raw"].str.extract(r"^(\d+)\s*-\s*(\d+)$")
    df["home_pts"] = pd.to_numeric(score[0], errors="coerce").astype("Int64")
    df["away_pts"] = pd.to_numeric(score[1], errors="coerce").astype("Int64")
    df["played"] = df["home_pts"].notna()
    df["scheduled"] = df["result_raw"].where(~df["played"])
    df.insert(0, "season", f"{season}-{str(season + 1)[-2:]}")
    df["date"] = pd.to_datetime(df["round_date"], format="%d/%m/%Y")
    return df.drop(columns="result_raw").sort_values(["round", "game_id"]).reset_index(drop=True)


def team_games(cal: pd.DataFrame, pattern: str) -> pd.DataFrame:
    mask = cal["home"].str.contains(pattern, case=False) | cal["away"].str.contains(pattern, case=False)
    return cal[mask]


def opponents_last_n(cal: pd.DataFrame, team_pattern: str, n: int) -> list[str]:
    own = team_games(cal, team_pattern)
    played = cal[cal["played"]].sort_values("date")
    opp = set(own["home"]) | set(own["away"])
    opp = {t for t in opp if not re.search(team_pattern, t, re.I)}
    ids = []
    for t in sorted(opp):
        g = played[(played["home"] == t) | (played["away"] == t)].tail(n)
        ids += g["game_id"].tolist()
    return ids


def main() -> None:
    ap = argparse.ArgumentParser(description="LF Endesa calendar and data update.")
    ap.add_argument("--season", type=int, default=2026, help="first year of the season (2026 = 2026/27)")
    ap.add_argument("--team", default="ZARAGOZA", help="text that identifies the team")
    ap.add_argument("--download", action="store_true", help="download and parse the team's played games")
    ap.add_argument("--opponents-last", type=int, default=0, metavar="N",
                    help="also download each opponent's last N played games")
    ap.add_argument("--all-played", action="store_true",
                    help="download every played game of the league (implies --download)")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cal = read_calendar_sync(args.season)
    cal_csv = OUT_DIR / f"calendar_{args.season}.csv"
    cal.to_csv(cal_csv, index=False)
    print(f"Calendar: {len(cal)} games, {int(cal['played'].sum())} played, "
          f"{cal['round'].nunique()} rounds -> {cal_csv.relative_to(ROOT)}")

    mine = team_games(cal, args.team)
    done = mine[mine["played"]]
    print(f"\n{args.team}: {len(done)} played / {len(mine)} total")
    for _, g in done.iterrows():
        print(f"  J{g['round']:>2} {g['round_date']}  {g['home']} {g['home_pts']}-{g['away_pts']} {g['away']}  [{g['game_id']}]")
    nxt = mine[~mine["played"]].head(1)
    if not nxt.empty:
        g = nxt.iloc[0]
        print(f"  next: J{g['round']} {g['home']} vs {g['away']} ({g['scheduled']})")

    if not (args.download or args.all_played):
        return
    ids = done["game_id"].tolist()
    if args.all_played:
        ids += cal.loc[cal["played"], "game_id"].tolist()
    if args.opponents_last:
        ids += opponents_last_n(cal, args.team, args.opponents_last)
    ids = list(dict.fromkeys(ids))  # unique, keep order
    print(f"\nDownloading {len(ids)} games (already downloaded ones are skipped)...")
    asyncio.run(feb_scraper.main(ids, force=False, show=False))
    print("\nConverting to CSV...")
    metas = [m for gid in ids if (m := parse_feb.process(gid))]
    parse_feb.update_games_csv(metas)


def read_calendar_sync(season: int) -> pd.DataFrame:
    return asyncio.run(read_calendar(season))


if __name__ == "__main__":
    main()

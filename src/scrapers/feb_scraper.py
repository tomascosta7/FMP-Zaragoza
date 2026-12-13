"""
FEB Livescore scraper (LF Endesa).

Opens the public game page in a headless browser, exactly as a visitor would,
and saves the JSON the page itself receives:
  - BoxScore.json   (loaded with the page: box score)
  - KeyFacts.json   (loaded by the "Directo" tab: play-by-play)
  - ShotChart.json  (loaded by the "Gráfico de tiro" tab: shot chart with x/y)

Output: data/raw/feb/<game_id>/<Endpoint>.json

Usage:
    python src/scrapers/feb_scraper.py 2522866 [2522878 ...] [--force] [--show]
"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw" / "feb"
GAME_URL = "https://baloncestoenvivo.feb.es/partido/{game_id}"

# endpoint name -> tab that triggers it (None = loaded with the page)
ENDPOINTS = {
    "BoxScore": None,
    "KeyFacts": "Directo",
    "ShotChart": "Gráfico de tiro",
}
PAUSE_BETWEEN_GAMES_S = 3  # be polite with the server


async def wait_for(captured: dict, name: str, page, timeout_s: float = 15) -> bool:
    for _ in range(int(timeout_s * 4)):
        if name in captured:
            return True
        await page.wait_for_timeout(250)
    return False


async def dismiss_cookies(page) -> None:
    try:
        btn = page.get_by_role("button", name="Rechazar no necesarias")
        if await btn.first.is_visible(timeout=3000):
            await btn.first.click()
    except Exception:
        pass


async def fetch_game(context, game_id: str, force: bool = False) -> bool:
    out_dir = RAW_DIR / game_id
    if not force and all((out_dir / f"{e}.json").exists() for e in ENDPOINTS):
        print(f"[{game_id}] already downloaded (use --force to redo)")
        return True

    page = await context.new_page()
    captured: dict = {}

    async def on_response(resp):
        if "LiveStats.API/api/v1/" not in resp.url:
            return
        name = resp.url.split("/api/v1/")[1].split("/")[0]
        if name in ENDPOINTS and resp.ok and name not in captured:
            try:
                captured[name] = await resp.json()
            except Exception as exc:  # noqa: BLE001
                print(f"[{game_id}] could not read {name}: {exc}")

    page.on("response", on_response)
    try:
        await page.goto(GAME_URL.format(game_id=game_id), wait_until="networkidle", timeout=60000)
        await dismiss_cookies(page)
        await wait_for(captured, "BoxScore", page)

        for name, tab in ENDPOINTS.items():
            if tab is None or name in captured:
                continue
            await page.get_by_text(tab, exact=True).first.click()
            if not await wait_for(captured, name, page):
                print(f"[{game_id}] WARNING: {name} not received after clicking '{tab}'")
    finally:
        await page.close()

    missing = [e for e in ENDPOINTS if e not in captured]
    if len(captured) == 0:
        print(f"[{game_id}] ERROR: nothing captured")
        return False

    out_dir.mkdir(parents=True, exist_ok=True)
    for name, data in captured.items():
        (out_dir / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    status = "OK" if not missing else f"PARTIAL (missing: {', '.join(missing)})"
    print(f"[{game_id}] {status} -> {out_dir.relative_to(ROOT)}")
    return not missing


async def main(game_ids: list[str], force: bool, show: bool) -> int:
    ok = 0
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=not show)
        context = await browser.new_context(locale="es-ES")
        for i, gid in enumerate(game_ids):
            if await fetch_game(context, gid, force):
                ok += 1
            if i < len(game_ids) - 1:
                await asyncio.sleep(PAUSE_BETWEEN_GAMES_S)
        await browser.close()
    print(f"\nDone: {ok}/{len(game_ids)} games complete.")
    return 0 if ok == len(game_ids) else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Download FEB Livescore game data (raw JSON).")
    ap.add_argument("game_ids", nargs="+", help="FEB game IDs, e.g. 2522866")
    ap.add_argument("--force", action="store_true", help="download again even if files exist")
    ap.add_argument("--show", action="store_true", help="show the browser window (debug)")
    args = ap.parse_args()
    sys.exit(asyncio.run(main(args.game_ids, args.force, args.show)))

# FMP — Casademont Zaragoza (women) match analysis

Final Masters Project — Master in Sports Analytics, Universidad Europea (Real Madrid Graduate School).
Author: Tomás Costa

Match-analysis tool for Casademont Zaragoza's women's team (LF Endesa and EuroLeague Women):
pre-game and post-game reports across the five phases of the game, built on event data
(play-by-play, shot charts), coded video and own tracking.

## Structure

```
data/raw/feb/<game_id>/   raw JSON from the FEB live-stats pages (not in git)
data/processed/           clean CSVs (not in git)
src/scrapers/             data collection (FEB: feb_calendar, feb_scraper, feb_player_photos, feb_player_bio;
                          FIBA: fiba_scraper, fiba_photos, fiba_player_bio)
studio/                   the app: React + Vite frontend, Flask backend
src/parse_feb.py          raw JSON -> CSV (play-by-play, shots, box score)
src/possessions.py        possessions, team-game stats, lineups (see docs/data_notes.md)
notebooks/                exploration and analysis (01_exploracao_zaragoza.ipynb)
figures/                  charts exported by the notebooks
src/court.py, src/shots.py  FIBA half court drawing; shot coordinates in metres and zones
docs/                     notes and FMP documents
```

## Setup (macOS, Anaconda)

```bash
pip install -r requirements.txt
playwright install chromium
```

## Usage

```bash
# Season calendar + download and convert all of Zaragoza's played games
# (and the last 5 games of every opponent)
python src/scrapers/feb_calendar.py --team ZARAGOZA --download --opponents-last 5

# Every played game of the league (league averages / percentiles)
python src/scrapers/feb_calendar.py --all-played

# Possessions, team-game stats (pace, ORtg/DRtg, Four Factors) and lineups
python src/possessions.py

# Or game by game:
# 1. Collect raw data for one or more games (FEB game IDs)
python src/scrapers/feb_scraper.py 2522866

# 2. Convert to CSV
python src/parse_feb.py 2522866
```

Player photos and bio (once, after the games are downloaded; see assets/README.md):

```bash
python src/scrapers/feb_player_photos.py --team 1008630   # photos -> assets/players/
python src/scrapers/feb_player_bio.py --team 1008630      # position, height, weight, birth date, nationality
python src/player_bio.py                                  # check the merged bio
```

Bio: `data/manual/player_bio.csv` (by hand) wins over the FEB page (`data/processed/feb/player_bio_feb.csv`);
both are joined on the FEB player id. Unknown values show as "–", never zero.

## Automatic update (every day at 08:00)

`src/update_data.py` downloads only the new games of both competitions, converts them, validates the
final score of each new game (a game that fails goes to `data/quarantine/` and stays out of the
metrics), rebuilds possessions and player box scores, and writes a report to
`data/update_log/latest.md` (+ a macOS notification when there are new games or problems).

```bash
python src/update_data.py                  # run it by hand
bash tools/install_daily_update.sh         # schedule it daily at 08:00 (macOS launchd) + first run
bash tools/install_daily_update.sh --remove
```

## App (React + TypeScript + Vite frontend, Flask API)

```bash
conda activate zgz-tracking
python studio/backend/app.py        # http://localhost:5050
```

One app, one origin: Flask serves the API (`/api/...`) and the React build (`studio/frontend/dist`).
Analysis area (Zaragoza home, Competitors, player pages) next to the Tracking Studio. Details and how to
rebuild the interface: `studio/README.md`.

## Data sources

- Federación Española de Baloncesto — FEB Livescore (baloncestoenvivo.feb.es): play-by-play,
  shot charts and box scores of LF Endesa 2026-27. Data used for academic purposes only;
  raw data is not redistributed in this repository.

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
src/scrapers/             data collection (feb_calendar.py, feb_scraper.py)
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

## App (prototype)

```bash
streamlit run app/app.py
```

Team scouting view: league-percentile profile, interactive shot chart with zone efficiency,
lineup ratings and game log. Filters: team, games, players, zones.

## Data sources

- Federación Española de Baloncesto — FEB Livescore (baloncestoenvivo.feb.es): play-by-play,
  shot charts and box scores of LF Endesa 2026-27. Data used for academic purposes only;
  raw data is not redistributed in this repository.

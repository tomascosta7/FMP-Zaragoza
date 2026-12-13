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
src/scrapers/             data collection
src/parse_feb.py          raw JSON -> CSV (play-by-play, shots, box score)
notebooks/                exploration and analysis
docs/                     notes and FMP documents
```

## Setup (macOS, Anaconda)

```bash
pip install -r requirements.txt
playwright install chromium
```

## Usage

```bash
# 1. Collect raw data for one or more games (FEB game IDs)
python src/scrapers/feb_scraper.py 2522866

# 2. Convert to CSV
python src/parse_feb.py 2522866
```

## Data sources

- Federación Española de Baloncesto — FEB Livescore (baloncestoenvivo.feb.es): play-by-play,
  shot charts and box scores of LF Endesa 2026-27. Data used for academic purposes only;
  raw data is not redistributed in this repository.

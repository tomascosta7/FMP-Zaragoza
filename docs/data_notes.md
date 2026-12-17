# Data notes — FEB play-by-play (LF Endesa 2026-27)

## Possession rules (src/possessions.py)
- A possession ends with a made field goal (or the last free throw of the trip), a defensive
  rebound, a turnover or the end of the period. Offensive rebounds keep the same possession.
- FEB does not tag rebounds as offensive/defensive: classified from the team of the previous miss.
- Team rebounds after a missed non-final free throw are dead-ball records and are ignored.
- Free throws from technical fouls do not change possession; their points count in team totals.
- Offensive fouls with no turnover logged at the same clock count as turnovers (12 of 206).
- FEB logs 155 team turnovers ("Equipo": shot-clock, 5 s, etc.). They count for possessions,
  but are not in the players' box score.
- Lineups come from the substitution log (starters are logged as "Entra a pista" at tip-off).

## Validation vs official box score (94 games, 188 team-games, round 12)
| stat | exact match |
|---|---|
| FGA, 3PA, FTA | 188/188 |
| points | 187/188 (one game: 1 free throw with no result in the feed) |
| player turnovers | 185/188 |
| player offensive rebounds | 184/188 |

Possessions per team-game: 73.9 on average; own vs opponent possessions differ by ~1 per game
(expected: the team that starts/ends each period can have one more).

## Known source issues
- 4 games where the shot chart has one shot fewer than the play-by-play
  (2522783, 2522801, 2522852, 2522869).

## EuroLeague Women (FIBA) — added 14 Dec 2026

- Source: public game pages of fiba.basketball (EuroLeague Women 2026-27). The schedule, play-by-play
  (with shot x/y) and rosters are embedded in each page's HTML. `src/scrapers/fiba_scraper.py`
  downloads them (uses `truststore` so Python trusts the macOS certificates).
- `src/parse_fiba.py` translates FIBA actions to the FEB CSV format, so `possessions.py --comp fiba`,
  the game phases and every metric run unchanged on both competitions.
- Starters are not in the page: inferred from the first-quarter play-by-play (5 per team in all 56 games).
- Checks: final score of the play-by-play = official score in 56/56 games; team points 112/112;
  possession count vs Oliver estimate +0.78 per team-game (109/112 within ±3).
- Shot coordinates: half court, x across the width (0-280 = 15 m), y from the baseline, same scale.
  With the rim at the official 1.575 m the 2-pt / 3-pt split falls at ~6.7 m: no offset correction
  needed (FEB needs 0.5 m).
- FIBA tags made baskets ("points from fastbreak", "second chance", "after turnover"). 95.8 % of the
  FIBA fastbreak points fall in our Transition phase (recall). Our Transition is wider (all first
  attempts ≤ 8 s: 2,096 points vs 545 tagged as fastbreak). The second-chance and after-turnover tags
  are used far less than the events they describe, so they are not used for validation.

## EuroLeague Women calendar and stages — 17 Dec 2026

- `calendar.csv` is built from the whole FIBA schedule (`games.json`): played and upcoming games, with
  `phase` / `phase_code` (RS-FR First Round, groups A-D; RS-SR Second Round, groups E-F; then the
  play-offs), `group`, and FIBA's placeholders for play-off games whose teams are not known yet
  ("1st of group E"). Matchday = week of the competition over the whole schedule, so played games keep
  their number. The daily update refreshes it, so the next stage appears on its own.
- Standings are per group stage (default: the latest stage Zaragoza plays in). Second Round tables count
  every regular-season game between the six teams of the group, i.e. the First Round games between teams
  of the same group are carried over (official EuroLeague Women format; to confirm against the FIBA table).

## EuroLeague Women scope — 17 Dec 2026

- Only the competition itself: First Round, Second Round and the play-offs. The 8 qualifier games
  (September) are left out by `parse_fiba.py` (raw files kept; old CSVs moved to
  `data/processed/fiba/excluded_qualifiers/`). Matchday 1 = first First Round week.
- Teams: the 12 of the latest group stage (Second Round). Competitor list, rankings, percentiles and
  league averages use these 12. The 4 teams knocked out in the First Round stay only as opponents
  (their games against the 12 count, as in the official season stats) and in the First Round standings.

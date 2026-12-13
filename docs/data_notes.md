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

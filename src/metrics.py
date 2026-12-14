"""Season-level team metrics, league percentiles and lineup ratings.

Shared by the notebooks and the app.
"""
import pandas as pd

# metric -> (label, higher is better?, number format)
PROFILE_METRICS = {
    "Net": ("Net Rating", True, "{:+.1f}"),
    "ORtg": ("Offense · ORtg", True, "{:.1f}"),
    "eFG%": ("Offense · eFG%", True, "{:.1%}"),
    "TS%": ("Offense · TS%", True, "{:.1%}"),
    "TOV%": ("Offense · TOV%", False, "{:.1%}"),
    "ORB%": ("Offense · ORB%", True, "{:.1%}"),
    "FTr": ("Offense · FT rate", True, "{:.3f}"),
    "DRtg": ("Defense · DRtg", False, "{:.1f}"),
    "Opp eFG%": ("Defense · Opp eFG%", False, "{:.1%}"),
    "Opp TS%": ("Defense · Opp TS%", False, "{:.1%}"),
    "Opp TOV%": ("Defense · Forced TOV%", True, "{:.1%}"),
    "DRB%": ("Defense · DRB%", True, "{:.1%}"),
    "Opp FTr": ("Defense · Opp FT rate", False, "{:.3f}"),
    "Pace": ("Pace (poss/40)", True, "{:.1f}"),
}


def season_table(team_games: pd.DataFrame) -> pd.DataFrame:
    """One row per team: record, pace, ratings and Four Factors (offense and defense),
    aggregated over possessions (not averaged per game)."""
    opp = team_games[["game_id", "team", "fga", "fgm", "fg3m", "fta", "ftm", "tov", "oreb", "dreb"]].add_prefix("o_")
    t = team_games.merge(opp, left_on=["game_id", "opp"], right_on=["o_game_id", "o_team"])
    s = t.groupby("team").agg(
        G=("game_id", "count"), W=("win", "sum"), pace=("pace40", "mean"),
        pts=("pts", "sum"), opp_pts=("opp_pts", "sum"), poss=("poss", "sum"), opp_poss=("opp_poss", "sum"),
        fga=("fga", "sum"), fgm=("fgm", "sum"), fg3m=("fg3m", "sum"), fta=("fta", "sum"), ftm=("ftm", "sum"),
        tov=("tov", "sum"), oreb=("oreb", "sum"), dreb=("dreb", "sum"),
        o_fga=("o_fga", "sum"), o_fgm=("o_fgm", "sum"), o_fg3m=("o_fg3m", "sum"), o_fta=("o_fta", "sum"), o_ftm=("o_ftm", "sum"),
        o_tov=("o_tov", "sum"), o_oreb=("o_oreb", "sum"), o_dreb=("o_dreb", "sum"))
    out = pd.DataFrame({
        "G": s.G, "W": s.W, "L": s.G - s.W, "Pace": s.pace,
        "ORtg": 100 * s.pts / s.poss, "DRtg": 100 * s.opp_pts / s.opp_poss,
        "eFG%": (s.fgm + .5 * s.fg3m) / s.fga, "TOV%": s.tov / s.poss,
        # True Shooting %: PTS / (2 * (FGA + 0.44 * FTA)); 0.44 kept (LF Endesa 0.433, CI 0.423-0.443)
        "TS%": s.pts / (2 * (s.fga + 0.44 * s.fta)),
        "ORB%": s.oreb / (s.oreb + s.o_dreb), "FTr": s.ftm / s.fga,
        "Opp eFG%": (s.o_fgm + .5 * s.o_fg3m) / s.o_fga, "Opp TOV%": s.o_tov / s.opp_poss,
        "Opp TS%": s.opp_pts / (2 * (s.o_fga + 0.44 * s.o_fta)),
        "DRB%": s.dreb / (s.dreb + s.o_oreb), "Opp FTr": s.o_ftm / s.o_fga,
    })
    out["Net"] = out["ORtg"] - out["DRtg"]
    return out


def league_profile(season: pd.DataFrame, team: str) -> pd.DataFrame:
    """Percentile (100 = best) and rank of one team for every profile metric."""
    n = len(season)
    rows = []
    for m, (label, higher_better, fmt) in PROFILE_METRICS.items():
        rank = int(season[m].rank(ascending=not higher_better, method="min")[team])
        rows.append({"metric": m, "label": label, "value": season.loc[team, m],
                     "value_fmt": fmt.format(season.loc[team, m]), "rank": rank, "n": n,
                     "percentile": 100 * (n - rank) / (n - 1),
                     "league_median_fmt": fmt.format(season[m].median())})
    return pd.DataFrame(rows)


def lineup_ratings(poss: pd.DataFrame, team: str, players: pd.DataFrame, min_poss: int = 0) -> pd.DataFrame:
    """ORtg / DRtg / Net for every five-player unit of a team (offense + defense possessions)."""
    o = poss[poss["off_team"] == team].groupby("off_lineup").agg(off_poss=("pts", "size"), pts_for=("pts", "sum"))
    d = poss[poss["def_team"] == team].groupby("def_lineup").agg(def_poss=("pts", "size"), pts_against=("pts", "sum"))
    lu = o.join(d, how="outer").fillna(0)
    lu["poss"] = lu["off_poss"] + lu["def_poss"]
    lu = lu[lu["poss"] >= min_poss].copy()
    lu["ORtg"] = 100 * lu["pts_for"] / lu["off_poss"].where(lu["off_poss"] > 0)
    lu["DRtg"] = 100 * lu["pts_against"] / lu["def_poss"].where(lu["def_poss"] > 0)
    lu["Net"] = lu["ORtg"] - lu["DRtg"]
    name = players.set_index("license")["player"].to_dict()
    short = {k: v.split(". ", 1)[-1].title() for k, v in name.items()}
    lu["Lineup"] = [" · ".join(sorted(short.get(p, p) for p in str(k).split("-"))) for k in lu.index]
    return lu.reset_index(drop=True)[["Lineup", "poss", "off_poss", "def_poss", "ORtg", "DRtg", "Net"]]

"""Player box scores (one row per player and game) built from the play-by-play and possessions.

Same method for LF Endesa (FEB) and EuroLeague Women (FIBA), so both competitions are comparable:
- counting stats (points, shots, rebounds, assists, steals, blocks, turnovers, fouls) from the
  play-by-play events, using the same event enrichment as possessions.py;
- minutes on court = time of the possessions in which the player is in one of the two lineups;
- on-court +/- and team possessions / field goals while on court (for USG% and AST%).

FEB publishes an official box score: `python3 src/player_stats.py --check` compares minutes and
points with it.

Output: data/processed/<comp>/player_games.csv

Usage:
    python3 src/player_stats.py            # both competitions
    python3 src/player_stats.py --check    # + comparison with the official FEB box score
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from possessions import enrich  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PHASE_COLS = {"Offensive transition": "pts_transition", "Organized attack": "pts_organized",
              "Set pieces": "pts_set_pieces"}
COUNTS = ["pts", "fgm", "fga", "fg3m", "fg3a", "ftm", "fta", "oreb", "dreb", "ast", "stl", "blk", "tov", "pf"]


def game_box(pbp: pd.DataFrame, poss: pd.DataFrame) -> pd.DataFrame:
    df = enrich(pbp)
    gid = str(pbp["game_id"].iloc[0])
    ev = df[df["idLicense"].notna()].copy()
    a = ev["action"]
    fga, ft = a.eq("shoot"), a.eq("fthrow")
    ev = ev.assign(
        pts=ev["pts"], fga=fga.astype(int), fgm=(fga & ev["made"]).astype(int),
        fg3a=(fga & ev["is_3"]).astype(int), fg3m=(fga & ev["is_3"] & ev["made"]).astype(int),
        fta=ft.astype(int), ftm=(ft & ev["made"]).astype(int),
        oreb=(a.eq("rebound") & ev["reb_type"].eq("off")).astype(int),
        dreb=(a.eq("rebound") & ev["reb_type"].eq("def")).astype(int),
        ast=a.eq("assist").astype(int), stl=a.eq("recovery").astype(int), blk=a.eq("blockshot").astype(int),
        tov=a.eq("lose").astype(int), pf=a.eq("foul").astype(int))
    box = ev.groupby(["idLicense", "idTeam"])[COUNTS].sum().reset_index()

    # points by game phase: each scoring event -> the possession of her team that contains it
    pp = poss.loc[poss["game_id"] == gid, ["off_team_id", "start_s", "end_s", "phase5_off"]].sort_values("start_s")
    sc = ev.loc[ev["pts"] > 0, ["idLicense", "idTeam", "elapsed_s", "pts"]].sort_values("elapsed_s")
    sc = pd.merge_asof(sc.astype({"elapsed_s": float, "idTeam": str}), pp.astype({"start_s": float, "off_team_id": str}),
                       left_on="elapsed_s",
                       right_on="start_s", left_by="idTeam", right_by="off_team_id", direction="backward")
    sc["ph"] = sc["phase5_off"].map(PHASE_COLS).fillna("pts_other_phase")
    ph = sc.pivot_table(index=["idLicense", "idTeam"], columns="ph", values="pts", aggfunc="sum", fill_value=0)
    ph = ph.reindex(columns=list(PHASE_COLS.values()) + ["pts_other_phase"], fill_value=0).reset_index()
    box = box.merge(ph, on=["idLicense", "idTeam"], how="left")
    box = box.rename(columns={"idLicense": "license", "idTeam": "team_id"})

    # on-court figures from the possessions
    p = poss[poss["game_id"] == gid].copy()
    p["dur"] = (p["end_s"] - p["start_s"]).clip(lower=0)
    rows = []
    for side, lu, me, opp in (("off", "off_lineup", "off_team_id", "def_team_id"),
                              ("def", "def_lineup", "def_team_id", "off_team_id")):
        x = p.assign(license=p[lu].astype(str).str.split("-")).explode("license")
        x["team_id"] = x[me].astype(str)
        g = x.groupby(["license", "team_id"]).agg(
            sec=("dur", "sum"), poss_n=("pts", "size"), pts_n=("pts", "sum"),
            fgm_n=("fgm", "sum"), fga_n=("fga", "sum"), fta_n=("fta", "sum"), tov_n=("tov", "sum"))
        g.columns = [f"{c}_{side}" for c in g.columns]
        rows.append(g)
    oc = rows[0].join(rows[1], how="outer").fillna(0).reset_index()
    oc["sec_on"] = oc["sec_off"] + oc["sec_def"]
    oc = oc.rename(columns={"poss_n_off": "on_off_poss", "pts_n_off": "on_pts_for", "fgm_n_off": "on_team_fgm",
                            "fga_n_off": "on_team_fga", "fta_n_off": "on_team_fta", "tov_n_off": "on_team_tov",
                            "poss_n_def": "on_def_poss", "pts_n_def": "on_pts_against"})
    keep = ["license", "team_id", "sec_on", "on_off_poss", "on_def_poss", "on_pts_for", "on_pts_against",
            "on_team_fgm", "on_team_fga", "on_team_fta", "on_team_tov"]
    box = box.merge(oc[keep], on=["license", "team_id"], how="outer").fillna(0)
    box["min"] = box["sec_on"] / 60
    box["plus_minus"] = box["on_pts_for"] - box["on_pts_against"]
    box.insert(0, "game_id", gid)
    return box.drop(columns="sec_on")


def build(comp: str) -> pd.DataFrame:
    data = ROOT / "data" / "processed" / comp
    poss = pd.read_csv(data / "possessions.csv", dtype={"game_id": str, "off_lineup": str, "def_lineup": str,
                                                       "off_team_id": str, "def_team_id": str})
    out = []
    for f in sorted(data.glob("*_pbp.csv")):
        pbp = pd.read_csv(f, dtype={"idLicense": "string", "idTeam": "string", "idPlayer": "string", "game_id": str})
        out.append(game_box(pbp, poss))
    pg = pd.concat(out, ignore_index=True)
    pg = pg[pg["license"].astype(str).str.len() > 0]
    pg.to_csv(data / "player_games.csv", index=False)
    return pg


def season_players(pg: pd.DataFrame, min_mpg: float = 10, min_gp: int = 3) -> pd.DataFrame:
    """One row per player (and team): totals, per game, per 40, shooting, advanced and on-court ratings.
    `qualified` marks the players used as the league reference for percentiles."""
    g = pg[pg["min"] > 0].copy()
    num = [c for c in g.columns if c not in ("game_id", "license", "team_id")]
    t = g.groupby(["license", "team_id"])[num].sum()
    t["gp"] = g.groupby(["license", "team_id"]).size()
    t["reb"] = t["oreb"] + t["dreb"]
    for c in ["min", "pts", "reb", "oreb", "dreb", "ast", "stl", "blk", "tov", "pf", "fg3m", "fga", "fg3a", "fta"]:
        t[f"{c}_pg"] = t[c] / t["gp"]
        if c != "min":
            t[f"{c}_p40"] = 40 * t[c] / t["min"].where(t["min"] > 0)
    t["fg_pct"] = t["fgm"] / t["fga"].where(t["fga"] > 0)
    t["fg2_pct"] = (t["fgm"] - t["fg3m"]) / (t["fga"] - t["fg3a"]).where(t["fga"] - t["fg3a"] > 0)
    t["fg3_pct"] = t["fg3m"] / t["fg3a"].where(t["fg3a"] > 0)
    t["ft_pct"] = t["ftm"] / t["fta"].where(t["fta"] > 0)
    t["efg"] = (t["fgm"] + .5 * t["fg3m"]) / t["fga"].where(t["fga"] > 0)
    t["ts"] = t["pts"] / (2 * (t["fga"] + .44 * t["fta"])).where(t["fga"] + t["fta"] > 0)
    used = t["fga"] + .44 * t["fta"] + t["tov"]
    t["usg"] = used / (t["on_team_fga"] + .44 * t["on_team_fta"] + t["on_team_tov"]).where(t["on_team_fga"] > 0)
    t["ast_pct"] = t["ast"] / (t["on_team_fgm"] - t["fgm"]).where(t["on_team_fgm"] - t["fgm"] > 0)
    t["tov_pct"] = t["tov"] / used.where(used > 0)
    t["three_rate"] = t["fg3a"] / t["fga"].where(t["fga"] > 0)
    t["ft_rate"] = t["fta"] / t["fga"].where(t["fga"] > 0)
    t["on_ortg"] = 100 * t["on_pts_for"] / t["on_off_poss"].where(t["on_off_poss"] > 0)
    t["on_drtg"] = 100 * t["on_pts_against"] / t["on_def_poss"].where(t["on_def_poss"] > 0)
    t["on_net"] = t["on_ortg"] - t["on_drtg"]
    t["pm_pg"] = t["plus_minus"] / t["gp"]
    t["qualified"] = (t["min_pg"] >= min_mpg) & (t["gp"] >= min_gp)
    return t.reset_index()


def check_feb(pg: pd.DataFrame) -> None:
    """Compare minutes and points with the official FEB box score (players matched via the pbp ids)."""
    data = ROOT / "data" / "processed" / "feb"
    ids, box = [], []
    for f in sorted(data.glob("*_pbp.csv")):
        ids.append(pd.read_csv(f, usecols=["game_id", "idPlayer", "idLicense"], dtype=str).dropna().drop_duplicates())
        b = data / f.name.replace("_pbp", "_boxscore")
        if b.exists():
            box.append(pd.read_csv(b, usecols=["game_id", "id", "min", "pts", "assist", "reb"], dtype=str))
    m = pd.concat(box).merge(pd.concat(ids), left_on=["game_id", "id"], right_on=["game_id", "idPlayer"])
    m = m.merge(pg.assign(license=pg["license"].astype(str)), left_on=["game_id", "idLicense"],
                right_on=["game_id", "license"], suffixes=("_off", ""))
    for ours, off, scale in (("min", "min_off", 60), ("pts", "pts_off", 1), ("ast", "assist", 1)):
        d = m[ours] - pd.to_numeric(m[off], errors="coerce") / scale
        print(f"  {ours:4s} exact or within 1: {(d.abs() <= 1).mean():.1%}   mean abs diff {d.abs().mean():.2f}")
    rb = m["oreb"] + m["dreb"] - pd.to_numeric(m["reb"], errors="coerce")
    print(f"  reb  exact or within 1: {(rb.abs() <= 1).mean():.1%}   mean abs diff {rb.abs().mean():.2f}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    for comp in ("feb", "fiba"):
        pg = build(comp)
        print(f"{comp}: {pg['game_id'].nunique()} games, {pg['license'].nunique()} players, {len(pg)} player-games")
        if args.check and comp == "feb":
            check_feb(pg)


if __name__ == "__main__":
    main()

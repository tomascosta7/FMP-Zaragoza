"""
Possession parser for FEB play-by-play (LF Endesa).

Splits every game into possessions and builds team-game stats (pace, ORtg/DRtg,
Four Factors), checked against the official box score.

Rules
- A possession belongs to the team with the ball; it ends with a made field goal
  (or the last free throw of an and-one/foul trip), a defensive rebound, a turnover
  or the end of the period. Offensive rebounds continue the same possession.
- Rebounds are classified offensive/defensive from the team of the previous miss.
- Team "rebounds" after a missed non-final free throw are dead-ball records: ignored.
- Free throws from technical fouls do not change possession (points counted apart).
- An offensive foul with no turnover logged at the same clock counts as a turnover.
- Lineups (5 + 5) come from the substitution log (starters are logged as "Entra").

Input : data/processed/feb/<game_id>_pbp.csv  (from parse_feb.py)
        data/processed/feb/<game_id>_boxscore.csv
Output: data/processed/feb/possessions.csv
        data/processed/feb/team_games.csv
        data/processed/feb/players.csv

Usage:
    python src/possessions.py            # every game with a pbp CSV
    python src/possessions.py 2522866    # specific games
"""
import argparse
import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "processed" / "feb"

OFFENSE_ACTIONS = {"shoot", "fthrow", "lose", "assist", "rebound", "recovery"}


# ---------------------------------------------------------------- event enrichment
def enrich(pbp: pd.DataFrame) -> pd.DataFrame:
    df = pbp.sort_values("num").reset_index(drop=True).copy()
    for c in ("idLicense", "idTeam"):
        df[c] = df[c].astype("string").str.replace(r"\.0$", "", regex=True)
    df["team_idx"] = pd.to_numeric(df["team_idx"], errors="coerce").astype("Int64")
    text = df["text"].fillna("")

    df["made"] = df["action"].isin(["shoot", "fthrow"]) & text.str.contains("ANOTADO")
    unknown = df["action"].isin(["shoot", "fthrow"]) & ~text.str.contains("ANOTADO|FALLADO")
    if unknown.any():  # e.g. "TIRO DE 1" with no result: use the score change
        total = df["scoreA"].astype(int) + df["scoreB"].astype(int)
        df.loc[unknown, "made"] = (total.diff().fillna(0) > 0)[unknown]
    df["is_fga"] = df["action"].eq("shoot")
    df["is_3"] = df["is_fga"] & text.str.contains("TIRO DE 3")
    df["pts"] = np.select([df["is_fga"] & df["made"] & df["is_3"],
                           df["is_fga"] & df["made"],
                           df["action"].eq("fthrow") & df["made"]], [3, 2, 1], 0)

    # clock key to group events that happen at the same instant
    df["clock_key"] = df["quarter"].astype(str) + "|" + df["time"].astype(str)

    # technical free throws: FT preceded (same clock) by a technical foul
    tech_ft = np.zeros(len(df), dtype=bool)
    last_foul_text = {}
    for i, r in df.iterrows():
        if r["action"] == "foul":
            last_foul_text[r["clock_key"]] = str(r["text"])
        elif r["action"] == "fthrow":
            ft = last_foul_text.get(r["clock_key"], "")
            tech_ft[i] = bool(re.search(r"T[ée]cnica", ft))
    df["tech_ft"] = tech_ft

    # last free throw of a trip: no later non-technical FT by the same team at the same clock
    df["last_ft"] = False
    fts = df[(df["action"] == "fthrow") & ~df["tech_ft"]]
    for _, g in fts.groupby(["clock_key", "team_idx"]):
        df.loc[g.index.max(), "last_ft"] = True

    # offensive fouls without a turnover at the same clock -> synthetic turnover
    to_keys = set(df.loc[df["action"] == "lose", "clock_key"] + "#" + df.loc[df["action"] == "lose", "idTeam"].fillna(""))
    off_foul = (df["action"] == "foul") & text.str.contains("Ofensiva")
    df["synthetic_to"] = off_foul & ~(df["clock_key"] + "#" + df["idTeam"].fillna("")).isin(to_keys)

    # rebounds: offensive / defensive / dead
    reb_type = pd.Series(pd.NA, index=df.index, dtype="string")
    last_miss_team, last_miss_nonfinal_ft = None, False
    for i, r in df.iterrows():
        a = r["action"]
        if a == "shoot" and not r["made"]:
            last_miss_team, last_miss_nonfinal_ft = r["team_idx"], False
        elif a == "fthrow" and not r["tech_ft"] and not r["made"]:
            last_miss_team, last_miss_nonfinal_ft = r["team_idx"], not r["last_ft"]
        elif a == "rebound":
            if last_miss_nonfinal_ft and pd.isna(r["idLicense"]):
                reb_type[i] = "dead"
            elif last_miss_team is None:
                reb_type[i] = "dead"
            else:
                reb_type[i] = "off" if r["team_idx"] == last_miss_team else "def"
            last_miss_team, last_miss_nonfinal_ft = None, False
        elif a in ("shoot", "lose", "period"):
            last_miss_team, last_miss_nonfinal_ft = None, False
    df["reb_type"] = reb_type.fillna("")
    df["team_reb"] = df["action"].eq("rebound") & df["idLicense"].isna()

    # which team has the ball according to this event (None = neutral event)
    off = df["team_idx"].where(df["action"].isin(OFFENSE_ACTIONS) | df["synthetic_to"])
    off = off.where(~(df["action"].eq("fthrow") & df["tech_ft"]))
    off = off.where(~df["reb_type"].eq("dead"))
    df["off_team"] = off
    return df


# ---------------------------------------------------------------- possession split
def split_possessions(df: pd.DataFrame, game_id: str, teams: dict) -> tuple[pd.DataFrame, list]:
    on_court = {0: set(), 1: set()}
    rows, cur, issues = [], None, []
    prev_end_type, prev_end_s = "period_start", 0.0

    def close(end_type, end_s):
        nonlocal cur, prev_end_type, prev_end_s
        if cur is None:
            return
        cur["end_type"], cur["end_s"] = end_type, end_s
        cur["duration_s"] = end_s - cur["start_s"] if end_s is not None and cur["start_s"] is not None else None
        rows.append(cur)
        prev_end_type, prev_end_s = end_type, end_s
        cur = None

    for _, r in df.iterrows():
        a, t, el = r["action"], r["team_idx"], r["elapsed_s"]

        if a == "period":
            if str(r["text"]).startswith(("Fin", "Final")):
                close("period_end", el)
                prev_end_type = "period_start"
            else:
                prev_end_type, prev_end_s = "period_start", el
            continue

        if a == "subst" and pd.notna(r["idLicense"]) and pd.notna(t):
            if "Entra" in str(r["text"]):
                on_court[int(t)].add(r["idLicense"])
            elif "Sale" in str(r["text"]):
                on_court[int(t)].discard(r["idLicense"])
            continue

        o = r["off_team"]
        if pd.isna(o):
            if a == "fthrow" and r["tech_ft"] and cur is not None:  # technical FT points kept apart
                cur["tech_pts_" + ("off" if t == cur["_o"] else "def")] += int(r["pts"])
            continue
        o = int(o)

        if cur is None or o != cur["_o"]:
            if cur is not None:  # ball changed hands without an explicit end event
                close(_infer_end(cur), el)
            cur = {
                "game_id": game_id, "_o": o,
                "quarter": int(r["quarter"]),
                "off_team_id": teams[o]["id"], "off_team": teams[o]["name"],
                "def_team_id": teams[1 - o]["id"], "def_team": teams[1 - o]["name"],
                "start_type": _start_type(prev_end_type, a),
                "start_s": prev_end_s if prev_end_s is not None else el,
                "off_lineup": "-".join(sorted(on_court[o])), "def_lineup": "-".join(sorted(on_court[1 - o])),
                "pts": 0, "fga": 0, "fgm": 0, "fg3a": 0, "fg3m": 0, "fta": 0, "ftm": 0,
                "oreb": 0, "tov": 0, "ast": 0, "tech_pts_off": 0, "tech_pts_def": 0,
                "_last": None,
            }
            if len(on_court[o]) != 5 or len(on_court[1 - o]) != 5:
                issues.append(f"lineup size {len(on_court[o])}/{len(on_court[1 - o])} at {r['clock_key']}")

        cur["pts"] += int(r["pts"])
        if a == "shoot":
            cur["fga"] += 1; cur["fgm"] += int(r["made"])
            cur["fg3a"] += int(r["is_3"]); cur["fg3m"] += int(r["is_3"] and r["made"])
        elif a == "fthrow":
            cur["fta"] += 1; cur["ftm"] += int(r["made"])
        elif a == "rebound" and r["reb_type"] == "off":
            cur["oreb"] += 1
        elif a == "lose" or r["synthetic_to"]:
            cur["tov"] += 1
        elif a == "assist":
            cur["ast"] += 1
        cur["_last"] = (a, bool(r["made"]), bool(r["last_ft"]), r["reb_type"])

    close("game_end", df["elapsed_s"].max())
    poss = pd.DataFrame(rows)
    if not poss.empty:
        poss = poss.drop(columns=["_o", "_last"])
        poss.insert(1, "poss_num", range(1, len(poss) + 1))
    return poss, issues


def _infer_end(cur: dict) -> str:
    a, made, last_ft, _ = cur["_last"] or (None, False, False, None)
    if a == "shoot" and made:
        return "made_fg"
    if a == "fthrow" and made:
        return "made_ft"
    if a in ("lose", "foul") or cur["tov"] and a not in ("shoot", "fthrow", "rebound"):
        return "turnover"
    return "def_rebound"  # missed shot/FT, recovered by the defence


def _start_type(prev_end: str, first_action: str) -> str:
    if prev_end == "period_start":
        return "period_start"
    if prev_end in ("made_fg", "made_ft"):
        return "after_made"
    if prev_end == "turnover":
        return "after_steal" if first_action == "recovery" else "after_dead_to"
    if prev_end == "def_rebound":
        return "after_def_rebound"
    return prev_end


# ---------------------------------------------------------------- team stats + validation
def team_game_stats(poss: pd.DataFrame, df: pd.DataFrame, box: pd.DataFrame, teams: dict, game_id: str):
    game_s = df["elapsed_s"].max()
    out, checks = [], []
    reb = df[df["action"] == "rebound"]
    for o in (0, 1):
        mine = poss[poss["off_team_id"] == teams[o]["id"]]
        opp = poss[poss["off_team_id"] == teams[1 - o]["id"]]
        dreb = int(((reb["team_idx"] == o) & (reb["reb_type"] == "def")).sum())
        opp_dreb = int(((reb["team_idx"] == 1 - o) & (reb["reb_type"] == "def")).sum())
        pts = int(mine["pts"].sum() + mine["tech_pts_off"].sum() + opp["tech_pts_def"].sum())
        opp_pts = int(opp["pts"].sum() + opp["tech_pts_off"].sum() + mine["tech_pts_def"].sum())
        n, n_opp = len(mine), len(opp)
        tech = df[(df["action"] == "fthrow") & df["tech_ft"] & (df["team_idx"] == o)]
        tech_fta, tech_ftm = len(tech), int(tech["made"].sum())
        fga, fgm, fg3m = mine["fga"].sum(), mine["fgm"].sum(), mine["fg3m"].sum()
        row = {
            "game_id": game_id, "team_id": teams[o]["id"], "team": teams[o]["name"],
            "opp_id": teams[1 - o]["id"], "opp": teams[1 - o]["name"], "home": o == 0,
            "pts": pts, "opp_pts": opp_pts, "win": pts > opp_pts,
            "poss": n, "opp_poss": n_opp,
            "pace40": round((n + n_opp) / 2 * 2400 / game_s, 1) if game_s else None,
            "ortg": round(100 * pts / n, 1) if n else None,
            "drtg": round(100 * opp_pts / n_opp, 1) if n_opp else None,
            "fga": int(fga), "fgm": int(fgm), "fg3a": int(mine["fg3a"].sum()), "fg3m": int(fg3m),
            "fta": int(mine["fta"].sum()) + tech_fta, "ftm": int(mine["ftm"].sum()) + tech_ftm,
            "oreb": int(mine["oreb"].sum()), "dreb": dreb, "tov": int(mine["tov"].sum()), "ast": int(mine["ast"].sum()),
            "efg": round((fgm + 0.5 * fg3m) / fga, 3) if fga else None,
            "tov_pct": round(mine["tov"].sum() / n, 3) if n else None,
            "orb_pct": round(mine["oreb"].sum() / (mine["oreb"].sum() + opp_dreb), 3) if (mine["oreb"].sum() + opp_dreb) else None,
            "ftr": round(mine["ftm"].sum() / fga, 3) if fga else None,
        }
        row["net"] = round(row["ortg"] - row["drtg"], 1) if row["ortg"] is not None and row["drtg"] is not None else None
        out.append(row)

        # checks against the official box score (player rows of this team)
        b = box[box["team_id"].astype(str) == str(teams[o]["id"])] if not box.empty else box
        if not b.empty:
            tov_players = int(((df["action"] == "lose") & (df["team_idx"] == o) & df["idLicense"].notna()).sum())
            off_player = int(((reb["team_idx"] == o) & (reb["reb_type"] == "off") & reb["idLicense"].notna()).sum())
            for name, ours, theirs in [
                ("pts", pts, b["pts"].astype(int).sum()),
                ("fga", int(fga), b["fga"].astype(int).sum()),
                ("fg3a", row["fg3a"], b["p3a"].astype(int).sum()),
                ("fta", row["fta"], b["p1a"].astype(int).sum()),
                ("tov_players", tov_players, b["to"].astype(int).sum()),
                ("oreb_players", off_player, b["ro"].astype(int).sum()),
            ]:
                checks.append({"game_id": game_id, "team": teams[o]["name"], "stat": name,
                               "pbp": int(ours), "box": int(theirs), "diff": int(ours) - int(theirs)})
    return pd.DataFrame(out), pd.DataFrame(checks)


# ---------------------------------------------------------------- main
def process(game_id: str):
    pbp = pd.read_csv(DATA / f"{game_id}_pbp.csv", dtype={"idLicense": "string", "idTeam": "string", "idPlayer": "string"})
    box_f = DATA / f"{game_id}_boxscore.csv"
    box = pd.read_csv(box_f, dtype={"team_id": str}) if box_f.exists() else pd.DataFrame()
    games = pd.read_csv(DATA / "games.csv", dtype=str).set_index("game_id")
    gm = games.loc[game_id]
    teams = {0: {"id": gm["home_id"], "name": gm["home"]}, 1: {"id": gm["away_id"], "name": gm["away"]}}

    df = enrich(pbp)
    poss, issues = split_possessions(df, game_id, teams)
    tg, checks = team_game_stats(poss, df, box, teams, game_id)

    names = df[df["idLicense"].notna()][["idLicense", "idTeam", "text"]].copy()
    names["player"] = names["text"].str.extract(r"^\([^)]*\)\s*([^:]+):")[0].str.strip()
    names = names.dropna(subset=["player"]).drop_duplicates("idLicense")[["idLicense", "idTeam", "player"]]
    return poss, tg, checks, issues, names


def main() -> None:
    ap = argparse.ArgumentParser(description="Split FEB play-by-play into possessions.")
    ap.add_argument("game_ids", nargs="*")
    args = ap.parse_args()
    ids = args.game_ids or sorted(f.name.split("_")[0] for f in DATA.glob("*_pbp.csv"))

    all_p, all_t, all_c, all_n, problems = [], [], [], [], {}
    for gid in ids:
        p, t, c, issues, n = process(gid)
        all_p.append(p); all_t.append(t); all_c.append(c); all_n.append(n)
        if issues:
            problems[gid] = issues
    poss = pd.concat(all_p, ignore_index=True)
    tg = pd.concat(all_t, ignore_index=True)
    checks = pd.concat(all_c, ignore_index=True)
    players = pd.concat(all_n).drop_duplicates("idLicense").rename(columns={"idLicense": "license", "idTeam": "team_id"})
    teams = tg[["team_id", "team"]].drop_duplicates()
    players = players.merge(teams, on="team_id", how="left")

    poss.to_csv(DATA / "possessions.csv", index=False)
    tg.to_csv(DATA / "team_games.csv", index=False)
    players.to_csv(DATA / "players.csv", index=False)
    checks.to_csv(DATA / "checks_possessions.csv", index=False)

    print(f"{len(ids)} games | {len(poss)} possessions | {len(players)} players")
    print(f"possessions per team-game: mean {tg['poss'].mean():.1f}  "
          f"(own vs opponent differ by {(tg['poss'] - tg['opp_poss']).abs().mean():.2f} on average)")
    print("\nCheck vs official box score (team-games with an exact match):")
    for stat, g in checks.groupby("stat"):
        print(f"  {stat:13s} {int((g['diff'] == 0).sum()):3d}/{len(g)}   mean abs diff {g['diff'].abs().mean():.2f}")
    print(f"\nlineup problems in {len(problems)} games: " + ", ".join(f"{k} ({len(v)})" for k, v in list(problems.items())[:10]))


if __name__ == "__main__":
    main()

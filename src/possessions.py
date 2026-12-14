"""
Possession parser for FEB play-by-play (LF Endesa).

Splits every game into possessions and builds team-game stats (pace, ORtg/DRtg,
Four Factors), checked against the official box score.

Possession definition (NBAstuffer / Dean Oliver,
https://www.nbastuffer.com/analytics101/possession/): a team uses a possession each time it
  1. makes a field goal,
  2. misses a field goal and does not get the offensive rebound,
  3. turns the ball over (player or team turnover),
  4. goes to the line for 2-3 free throws and makes the last one, or misses it without
     getting the offensive rebound.
Possessions are COUNTED event by event from the play-by-play (not estimated); the
estimation formulas are computed only to validate the count (team_games.csv).

Rules
- A possession belongs to the team with the ball; it ends with one of the events above
  or the end of the period. Offensive rebounds continue the same possession (they are
  logged as second chances, not new possessions).
- And-one free throws and technical free throws do not use a possession.
- Unsportsmanlike / disqualifying / disruptive fouls (FIBA): the fouled team shoots and
  keeps the ball, so the same possession continues (checked on the 2026-27 data).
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
    python src/possessions.py              # LF Endesa: every game with a pbp CSV
    python src/possessions.py 2522866      # specific games
    python src/possessions.py --comp fiba  # EuroLeague Women (data/processed/fiba)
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
    pending_timeout = False  # timeout logged after the previous possession ended
    pending_inbound = None   # dead-ball foul by the old offense: the new offense restarts with an inbound
    rows, cur, issues = [], None, []
    prev_end_type, prev_end_s = "period_start", 0.0

    def close(end_type, end_s):
        nonlocal cur, prev_end_type, prev_end_s
        if cur is None:
            return
        cur["end_type"], cur["end_s"] = end_type, end_s
        last = cur["_last"] or (None, False, False, None)
        # event that used the possession: shoot / fthrow / turnover (lose or offensive foul)
        # event that used the possession (for the possession definition / formulas)
        if end_type == "turnover":
            ev = "turnover"
        elif end_type in ("period_end", "game_end"):
            ev = last[0] if last[0] in ("shoot", "fthrow") else "period_end"  # buzzer miss = used
        else:  # made FG / made FT / defensive rebound: the last shot or free throw used it
            ev = cur.get("_last_shot") or "shoot"
        if ev == "fthrow" and cur.get("_ft_andone"):
            ev = "shoot"  # and-one: the field goal used the possession, not the free throw
        cur["end_event"] = ev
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

        if a == "timeout":
            if cur is not None and cur["first_att_s"] is None:
                cur["after_timeout"] = True   # timeout before the first attempt: the play is a set play
            else:
                pending_timeout = True
            continue

        # non-shooting defensive foul: play restarts with an inbound (FIBA: no free throws)
        if a == "foul" and pd.notna(t) and re.search(r"Tiros libres: 0\b", str(r["text"])) \
                and not re.search(r"Ofensiva|T[ée]cnica", str(r["text"])):
            if cur is not None and int(t) == cur["_o"]:
                pending_inbound = el                  # the team that had the ball fouls: ball already changed
            elif cur is not None and cur["first_att_s"] is None:
                cur["inbound_s"], cur["inbound_type"] = el, "after_foul"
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
                # it ended at its own last event (a rebound / steal by the new team happens at that moment)
                close(_infer_end(cur), el if a in ("rebound", "recovery") else cur["_last_el"])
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
                "second_chance_pts": 0, "_after_oreb": False,
                # official FIBA tags on made baskets (EuroLeague Women only), to validate phases
                "fiba_fastbreak_pts": 0, "fiba_second_chance_pts": 0, "fiba_after_to_pts": 0,
                "first_att_s": None, "after_timeout": pending_timeout,
                "inbound_s": pending_inbound, "inbound_type": "after_foul" if pending_inbound is not None else None,
                "_last": None,
            }
            pending_timeout, pending_inbound = False, None
            if cur["start_type"] == "after_dead_to":         # out of bounds / violation: inbound at the start
                cur["inbound_s"], cur["inbound_type"] = cur["start_s"], "after_dead_ball_turnover"
            if len(on_court[o]) != 5 or len(on_court[1 - o]) != 5:
                issues.append(f"lineup size {len(on_court[o])}/{len(on_court[1 - o])} at {r['clock_key']}")

        cur["pts"] += int(r["pts"])
        if cur["_after_oreb"]:
            cur["second_chance_pts"] += int(r["pts"])
        if r.get("tag_fastbreak") is True:
            cur["fiba_fastbreak_pts"] += int(r["pts"])
        if r.get("tag_second_chance") is True:
            cur["fiba_second_chance_pts"] += int(r["pts"])
        if r.get("tag_after_turnover") is True:
            cur["fiba_after_to_pts"] += int(r["pts"])
        if a == "shoot":
            cur["fga"] += 1; cur["fgm"] += int(r["made"]); cur["_last_shot"] = "shoot"
            if r["made"]:
                cur["_made_fg_clock"] = r["clock_key"]
            cur["fg3a"] += int(r["is_3"]); cur["fg3m"] += int(r["is_3"] and r["made"])
        elif a == "fthrow":
            cur["fta"] += 1; cur["ftm"] += int(r["made"]); cur["_last_shot"] = "fthrow"
            cur["_ft_andone"] = cur.get("_made_fg_clock") == r["clock_key"]
        elif a == "rebound" and r["reb_type"] == "off":
            cur["oreb"] += 1
            cur["_after_oreb"] = True
        elif a == "lose" or r["synthetic_to"]:
            cur["tov"] += 1
        elif a == "assist":
            cur["ast"] += 1
        if cur["first_att_s"] is None and (a in ("shoot", "fthrow", "lose") or r["synthetic_to"]):
            cur["first_att_s"] = el  # first shot, free-throw trip or turnover of the possession
        cur["_last"] = (a, bool(r["made"]), bool(r["last_ft"]), r["reb_type"])
        cur["_last_el"] = el

    close("game_end", df["elapsed_s"].max())
    poss = pd.DataFrame(rows)
    if not poss.empty:
        poss = poss.drop(columns=["_o", "_last", "_after_oreb", "_made_fg_clock", "_ft_andone", "_last_shot", "_last_el"], errors="ignore")
        poss.insert(1, "poss_num", range(1, len(poss) + 1))
        poss = add_phase(poss)
    return poss, issues


# ---------------------------------------------------------------- game phases
TRANSITION_S, EARLY_S, INBOUND_S = 8, 14, 8
PHASE5 = {  # detailed phase -> FMP phase (offense view / defense view)
    "Transition": ("Offensive transition", "Defensive transition"),
    "Early offense": ("Organized attack", "Organized defense"),
    "Half court": ("Organized attack", "Organized defense"),
    "Set piece - ATO": ("Set pieces", "Set pieces"),
    "Set piece - inbound": ("Set pieces", "Set pieces"),
    "No attempt": ("No attempt", "No attempt"),
}


def add_phase(poss: pd.DataFrame) -> pd.DataFrame:
    """FMP game phase of each possession (5 phases: organized attack/defense, offensive/defensive
    transition, set pieces). The play-by-play has no ball location, so the phase is inferred from time:
    the time from the start of the possession (or from the restart) to its first attempt
    (shot, free-throw trip or turnover).

    Set pieces (checked first)
      - Set piece - ATO     : a timeout before the first attempt
      - Set piece - inbound : first attempt <= 8 s after a dead-ball restart (inbound after an
                              out-of-bounds / violation turnover, or after a non-shooting foul)
    Otherwise, from the start of the possession
      - Transition    : <= 8 s
      - Early offense : 8-14 s   (sub-phase of organized attack; 14 s = FIBA shot-clock reset)
      - Half court    : > 14 s
      - No attempt    : the period ended before any attempt
    The offense's phase is the defense's phase too (offensive transition = defensive transition of the
    other team). Second chances after an offensive rebound stay in the phase of the first attempt.
    """
    p = poss.copy()
    p["time_to_first_att"] = p["first_att_s"] - p["start_s"]
    p["time_from_inbound"] = p["first_att_s"] - p["inbound_s"]
    t = p["time_to_first_att"]
    p["phase"] = np.select(
        [p["first_att_s"].isna(), p["after_timeout"].astype(bool),
         p["time_from_inbound"].le(INBOUND_S) & p["time_from_inbound"].ge(0),
         t <= TRANSITION_S, t <= EARLY_S],
        ["No attempt", "Set piece - ATO", "Set piece - inbound", "Transition", "Early offense"], "Half court")
    p["phase5_off"] = p["phase"].map(lambda x: PHASE5[x][0])
    p["phase5_def"] = p["phase"].map(lambda x: PHASE5[x][1])
    return p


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
            "second_chance_pts": int(mine["second_chance_pts"].sum()),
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
    out = add_possession_estimates(out)
    return pd.DataFrame(out), pd.DataFrame(checks)


def add_possession_estimates(rows: list) -> list:
    """Possession estimation formulas from NBAstuffer, used only to validate the PBP count.

    basic : 0.96 * (FGA + TOV + 0.44*FTA - OREB)
    oliver: 0.5 * [(FGA + 0.4*FTA - 1.07*ORB%*(FGA-FGM) + TOV) + same for the opponent]
    """
    for i, r in enumerate(rows):
        o = rows[1 - i]
        r["poss_est_basic"] = round(0.96 * (r["fga"] + r["tov"] + 0.44 * r["fta"] - r["oreb"]), 1)

        def side(a, b):
            orb = a["oreb"] / (a["oreb"] + b["dreb"]) if (a["oreb"] + b["dreb"]) else 0
            return a["fga"] + 0.4 * a["fta"] - 1.07 * orb * (a["fga"] - a["fgm"]) + a["tov"]
        r["poss_est_oliver"] = round(0.5 * (side(r, o) + side(o, r)), 1)
    return rows



# ---------------------------------------------------------------- league coefficients
def possession_coefficients(poss: pd.DataFrame, tg: pd.DataFrame, n_boot: int = 2000, seed: int = 7) -> pd.DataFrame:
    """LF Endesa versions of the NBA coefficients 0.44 and 0.96, with 95% CIs.

    ft_share_ending_possession = possessions used by a free-throw trip / all FTA   (NBA 0.44)
    scale_with_0.44           = counted possessions / (FGA + TOV + 0.44*FTA - OREB) (NBA 0.96)
    scale_with_own_ft_coef    = counted possessions / (FGA + TOV + ft_coef*FTA - OREB)
    Only possessions used by a shot, free throw or turnover are counted (not those ended by the clock).
    CIs: bootstrap resampling whole games, so they get narrower as the season adds games.
    """
    used = poss[~poss["end_event"].isin(["period_end", "game_end"])]
    g = pd.DataFrame({
        "used": used.groupby("game_id").size(),
        "ft_end": used[used["end_event"] == "fthrow"].groupby("game_id").size(),
    }).fillna(0)
    g = g.join(tg.groupby("game_id")[["fga", "tov", "oreb", "fta"]].sum(), how="inner")

    def stats(d):
        fta = d["fta"].sum()
        base = d["fga"].sum() + d["tov"].sum() - d["oreb"].sum()
        ft = d["ft_end"].sum() / fta
        return np.array([ft, d["used"].sum() / (base + 0.44 * fta), d["used"].sum() / (base + ft * fta)])

    point = stats(g)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(g), size=(n_boot, len(g)))
    boot = np.array([stats(g.iloc[i]) for i in idx])
    lo, hi = np.percentile(boot, [2.5, 97.5], axis=0)
    names = ["ft_share_ending_possession", "scale_with_0.44", "scale_with_own_ft_coef"]
    notes = ["possessions used by a free-throw trip / all FTA",
             "counted possessions / (FGA + TOV + 0.44*FTA - OREB)",
             "counted possessions / (FGA + TOV + ft_coef*FTA - OREB)"]
    return pd.DataFrame({"coefficient": names, "nba_reference": [0.44, 0.96, 0.96],
                         "lf_endesa": point.round(3), "ci95_low": lo.round(3), "ci95_high": hi.round(3),
                         "n_games": len(g), "note": notes})


def freeze_coefficients(coefs: pd.DataFrame, label: str, n_games: int) -> None:
    """Append the current values to docs/ (tracked by git) as the official values for a deadline."""
    out = ROOT / "docs" / "possession_coefficients_frozen.csv"
    rows = coefs.assign(label=label, frozen_on=pd.Timestamp.today().strftime("%Y-%m-%d"), n_games=n_games)
    rows = rows[["label", "frozen_on", "n_games", "coefficient", "nba_reference", "lf_endesa", "ci95_low", "ci95_high"]]
    rows.to_csv(out, mode="a", header=not out.exists(), index=False)
    print(f"\nFrozen as '{label}' ({n_games} games) -> {out.relative_to(ROOT)}")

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
    ap.add_argument("--comp", choices=["feb", "fiba"], default="feb",
                    help="feb = LF Endesa (default), fiba = EuroLeague Women")
    ap.add_argument("--freeze", metavar="LABEL",
                    help="save the current coefficients as the official values for a deadline, "
                         "e.g. --freeze '2nd delivery' (appended to docs/possession_coefficients_frozen.csv)")
    args = ap.parse_args()
    global DATA
    DATA = ROOT / "data" / "processed" / args.comp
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
    if checks.empty:
        print("\nNo official box score for these games: checked the final score in the parser instead.")
    else:
        print("\nCheck vs official box score (team-games with an exact match):")
    for stat, g in (checks.groupby("stat") if not checks.empty else []):
        print(f"  {stat:13s} {int((g['diff'] == 0).sum()):3d}/{len(g)}   mean abs diff {g['diff'].abs().mean():.2f}")
    # ---- validation of the PBP count against the NBAstuffer estimation formulas
    print("\nPBP count vs estimation formulas (per team-game):")
    used_n = (poss[poss["end_event"].isin(["period_end", "game_end"]) == False]
              .groupby(["game_id", "off_team_id"]).size().rename("poss_used"))
    tg = tg.merge(used_n, left_on=["game_id", "team_id"], right_index=True, how="left")
    tg.to_csv(DATA / "team_games.csv", index=False)
    for col in ("poss_est_basic", "poss_est_oliver"):
        d = tg["poss_used"] - tg[col]
        print(f"  {col:16s} mean diff {d.mean():+.2f}   mean abs diff {d.abs().mean():.2f}   "
              f"within +/-3: {int((d.abs() <= 3).sum())}/{len(d)}")

    # ---- league-specific coefficients (LF Endesa) instead of the NBA 0.44 / 0.96
    coefs = possession_coefficients(poss, tg)
    coefs.to_csv(DATA / "possession_coefficients.csv", index=False)
    print(f"\n{'EuroLeague Women' if args.comp == 'fiba' else 'LF Endesa'} possession coefficients ({tg['game_id'].nunique()} games, 95% CI by game bootstrap):")
    for _, c in coefs.iterrows():
        print(f"  {c['coefficient']:28s} {c['lf_endesa']:.3f}  (CI {c['ci95_low']:.3f}-{c['ci95_high']:.3f})"
              f"   NBA reference {c['nba_reference']}")
    print(f"  possessions ended by the clock (not used in formulas): "
          f"{int(poss['end_event'].isin(['period_end', 'game_end']).sum())}")
    if args.freeze:
        freeze_coefficients(coefs, f"{args.comp}: {args.freeze}", tg["game_id"].nunique())
    print(f"  second-chance points per team-game: {tg['second_chance_pts'].mean():.1f}")

    print(f"\nlineup problems in {len(problems)} games: " + ", ".join(f"{k} ({len(v)})" for k, v in list(problems.items())[:10]))


if __name__ == "__main__":
    main()

"""
FIBA (EuroLeague Women) raw JSON -> the same CSV formats used for the FEB data, so that
possessions.py, the game phases and every metric work on both competitions unchanged.

FIBA action codes are translated to the FEB vocabulary (action + Spanish text keywords that
possessions.py reads: ANOTADO/FALLADO, TIRO DE n, FALTA <type> ... Tiros libres: n, Entra/Sale...).
FIBA's own tags on made baskets (fastbreak, second chance, after turnover) are kept in extra
columns to validate the game-phase classification.

Starters are not in the page: they are inferred from the first-quarter play-by-play (a player whose
first event is not a substitution in, started the game).

Input : data/raw/fiba/<event>/<game_id>.json   (from scrapers/fiba_scraper.py)
Output: data/processed/fiba/<game_id>_pbp.csv, <game_id>_shots.csv, games.csv, calendar.csv

Usage:
    python src/parse_fiba.py
"""
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EVENT = "euroleague-women-26-27"
RAW = ROOT / "data" / "raw" / "fiba" / EVENT
OUT = ROOT / "data" / "processed" / "fiba"
COMPETITION = "EUROLEAGUE WOMEN"
# FIBA shot coordinates are on a HALF court: x across the width (0-280 = 15 m), y from the attacking
# baseline (same scale, 18.67 units per metre). Checked on all 2026-27 shots: centre of the court at
# x = 140, layups ~1.9 m from the baseline, and with the rim at the official 1.575 m the 2-pt / 3-pt
# attempts split at ~6.7 m (the 3-pt line is 6.75 m), so no offset correction is needed (unlike FEB).
UNITS_PER_M = 280 / 15
# shots.py works in the FEB frame (x = % of the full-court length, with FEB's rim at 2.1 m; y = % of
# the width), so FIBA metres are written in that frame and shots.py stays the same for both.
FEB_RIM_SHIFT_M = 2.1 - 1.575

FOUL_TYPES = [("Offensive", "Ofensiva"), ("Technical", "Técnica"), ("Unsportsmanlike", "Antideportiva"),
              ("Disqualifying", "Descalificante"), ("Disruptive", "Disruptiva")]


def clock_to_s(t: str) -> float:
    m, s = str(t).split(":")
    return int(m) * 60 + float(s)


def elapsed(q: int, t: str) -> float:
    left = clock_to_s(t)
    return (q - 1) * 600 + (600 - left) if q <= 4 else 2400 + (q - 5) * 300 + (300 - left)


def period_number(name: str) -> int:
    if name.startswith("Q"):
        return int(name[1:])
    return 4 + int(re.sub(r"\D", "", name) or 1)  # OT1 -> 5


def nid(v):
    return None if v in (None, "$undefined", "") else str(v)


def translate(a: dict) -> tuple[str, str]:
    """FIBA action -> (FEB action, FEB-style text after 'TEAM PLAYER:')."""
    ac, txt = a.get("ac"), a.get("txt") or ""
    made = bool(a.get("made")) or (" made" in txt and "missed" not in txt)
    res = "ANOTADO" if made else "FALLADO"
    if ac in ("P2", "P3"):
        return "shoot", f"TIRO DE {ac[1]} {res} [{txt}]"
    if ac == "FT":
        return "fthrow", f"TIRO DE 1 {res} [{txt}]"
    if ac in ("REB", "TREB"):
        return "rebound", f"REBOTE [{txt}]"
    if ac == "TO":
        return "lose", f"PÉRDIDA [{txt}]"
    if ac == "ST":
        return "recovery", "ROBO"
    if ac == "ASS":
        return "assist", "ASISTENCIA"
    if ac == "BS":
        return "blockshot", "TAPÓN"
    if ac in ("FOUL", "CFOUL", "BFOUL"):
        kind = "Técnica" if ac in ("CFOUL", "BFOUL") else next((es for en, es in FOUL_TYPES if en in txt), "Personal")
        m = re.search(r"(\d) free throws? awarded", txt)
        return "foul", f"FALTA {kind} [{txt}]. Tiros libres: {m.group(1) if m else 0}"
    if ac == "RFOUL":
        return "foul_drawn", "FALTA RECIBIDA"
    if ac == "SUBST":
        return "subst", "Sustitución (Entra a pista)" if a.get("in") == "IN" else "Sustitución (Sale de pista)"
    if ac == "TIMO":
        return "timeout", "TIEMPO MUERTO"
    if ac in ("JB", "JS"):
        return "jumpball", f"SALTO [{txt}]"
    return ac.lower() if ac else "other", txt


def infer_starters(q1: list, team_ids: list) -> dict:
    first = {}
    for a in q1:
        pid, tid = nid(a.get("pId")), nid(a.get("oId"))
        if pid and tid in team_ids and pid not in first:
            first[pid] = (tid, not (a.get("ac") == "SUBST" and a.get("in") == "IN"))
    starters = {t: [p for p, (tt, s) in first.items() if tt == t and s] for t in team_ids}
    return starters


def parse_game(d: dict) -> tuple[pd.DataFrame, pd.DataFrame, dict, list]:
    g = d["game"]
    gid = str(g["gameId"])
    teams = {0: g["teamA"], 1: g["teamB"]}
    tid = {i: str(t["organisationId"]) for i, t in teams.items()}
    idx = {v: k for k, v in tid.items()}
    names = {}
    for key, i in (("playersTeamA", 0), ("playersTeamB", 1)):
        for p in d.get(key) or []:
            names[str(p["personId"])] = (f"{p['firstName'][:1]}. {p['lastName']}".upper(), p.get("uniformNumber"), i)

    periods = sorted(d["playByPlay"]["items"].items(), key=lambda kv: period_number(kv[0]))
    rows, issues = [], []
    q1 = periods[0][1]["items"] if periods else []
    starters = infer_starters(sorted(q1, key=lambda a: a["order"]), list(tid.values()))
    for t, s in starters.items():
        if len(s) != 5:
            issues.append(f"{len(s)} starters inferred for team {t}")

    num = 0
    def add(q, t, action, text, a=None, pid=None, team=None):
        nonlocal num
        num += 1
        i = idx.get(team) if team else None
        prefix = f"({teams[i]['officialName'].upper()}) " if i is not None else ""
        who = f"{names[pid][0]}: " if pid in names else ""
        a = a or {}
        txt = a.get("txt") or ""
        rows.append({
            "game_id": gid, "num": num, "text": prefix + who + text, "time": t, "quarter": q,
            "idPlayer": pid, "idLicense": pid, "idTeam": team, "action": action,
            "team_name": teams[i]["officialName"].upper() if i is not None else None, "team_idx": i,
            "scoreA": a.get("SA", 0), "scoreB": a.get("SB", 0), "elapsed_s": elapsed(q, t),
            "fiba_ac": a.get("ac"), "fiba_txt": txt,
            "tag_fastbreak": "fastbreak" in txt, "tag_second_chance": "second chance" in txt,
            "tag_after_turnover": "after turnover" in txt,
            "x_raw": a.get("x"), "y_raw": a.get("y"), "made_flag": a.get("made")})

    for pname, per in periods:
        q = period_number(pname)
        items = sorted(per["items"], key=lambda a: a["order"])
        for a in items:
            ac = a.get("ac")
            if ac in ("STARTG", "ENDG"):
                continue
            if ac == "STARTP":
                add(q, a["Time"], "period", f"Comienzo del Cuarto {q}", a)
                if q == 1:  # FEB logs the starters as substitutions in at 10:00
                    for t, ps in starters.items():
                        for p in ps:
                            add(q, a["Time"], "subst", "Sustitución (Entra a pista)", a, p, t)
                continue
            if ac == "ENDP":
                add(q, a["Time"], "period", f"Fin del Cuarto {q}", a)
                continue
            action, text = translate(a)
            add(q, a["Time"], action, text, a, nid(a.get("pId")), nid(a.get("oId")))

    pbp = pd.DataFrame(rows)
    # shots: field goals with x/y, as % of the full court like the FEB shot chart
    s = pbp[(pbp["fiba_ac"].isin(["P2", "P3"])) & pbp["x_raw"].notna()].copy()
    shots = pd.DataFrame({
        "game_id": gid, "made": s["text"].str.contains("ANOTADO").astype(int), "time": s["time"],
        "x": (100 * (s["y_raw"].astype(float) / UNITS_PER_M + FEB_RIM_SHIFT_M) / 28).clip(upper=49.9),
        "y": 100 * (s["x_raw"].astype(float) / UNITS_PER_M) / 15,
        "x_raw": s["x_raw"], "y_raw": s["y_raw"], "team_idx": s["team_idx"],
        "jersey": [names.get(p, (None, None))[1] for p in s["idPlayer"]], "quarter": s["quarter"],
        "team_id": s["idTeam"], "team_name": s["team_name"], "player_id": s["idPlayer"],
        "player_name": [names.get(p, (None,))[0] for p in s["idPlayer"]], "elapsed_s": s["elapsed_s"],
        "pbp_num": s["num"], "pbp_text": s["text"], "shot_type": s["fiba_txt"]})
    game_row = {
        "game_id": gid, "competition": COMPETITION, "round": g.get("round", {}).get("roundName"),
        "start_time": g.get("gameDateTime"), "venue": g.get("venueName"),
        "home_id": tid[0], "home": teams[0]["officialName"].upper(), "home_pts": g.get("teamAScore"),
        "away_id": tid[1], "away": teams[1]["officialName"].upper(), "away_pts": g.get("teamBScore"),
        "status": "FINISHED", "group": g.get("groupPairingCode")}
    # check: the final score of the play-by-play is the official one
    last = pbp.iloc[-1]
    if (int(last["scoreA"]), int(last["scoreB"])) != (int(g["teamAScore"]), int(g["teamBScore"])):
        issues.append(f"final score pbp {last['scoreA']}-{last['scoreB']} vs official {g['teamAScore']}-{g['teamBScore']}")
    return pbp, shots, game_row, issues


def first_round_order() -> int:
    """roundOrder of the First Round in the FIBA schedule: anything before it is the qualifiers."""
    sched = json.loads((RAW / "games.json").read_text())
    orders = [g["round"]["roundOrder"] for g in sched if (g.get("round") or {}).get("roundCode") == "RS-FR"]
    return min(orders)


def in_scope(g: dict, start: int) -> bool:
    """Only the competition itself (First Round, Second Round, play-offs). The qualifiers are left out."""
    return (g.get("round") or {}).get("roundOrder", 0) >= start


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files = sorted(f for f in RAW.glob("*.json") if f.stem.isdigit())
    if not files:
        raise SystemExit(f"No games in {RAW.relative_to(ROOT)} - run src/scrapers/fiba_scraper.py first.")
    start = first_round_order()
    games, problems, skipped = [], {}, []
    for f in files:
        d = json.loads(f.read_text())
        if not in_scope(d["game"], start):
            skipped.append(f.stem)
            continue
        pbp, shots, row, issues = parse_game(d)
        pbp.to_csv(OUT / f"{row['game_id']}_pbp.csv", index=False)
        shots.to_csv(OUT / f"{row['game_id']}_shots.csv", index=False)
        games.append(row)
        if issues:
            problems[row["game_id"]] = issues
    # CSVs of qualifier games made by an older version: moved out of the analysis folder (kept, not deleted)
    old = OUT / "excluded_qualifiers"
    for gid in skipped:
        for f in OUT.glob(f"{gid}_*.csv"):
            old.mkdir(exist_ok=True)
            f.replace(old / f.name)
    if skipped:
        print(f"{len(skipped)} qualifier games left out (raw files kept in {RAW.relative_to(ROOT)})")
    games = pd.DataFrame(games)
    games.to_csv(OUT / "games.csv", index=False)
    build_calendar(games)
    print(f"{len(games)} games parsed -> {OUT.relative_to(ROOT)}")
    for k, v in problems.items():
        print(f"  {k}: " + "; ".join(v))
    if not problems:
        print("  all games: final score OK, 5 starters per team")


PHASE_SHORT = {"RS-FR": "First Round", "RS-SR": "Second Round"}


def build_calendar(games: pd.DataFrame) -> None:
    """Full season calendar (played AND upcoming games) from the FIBA schedule (games.json).

    matchday (`round`) = week of the competition over the whole schedule (one game a week), so the
    numbers of played games do not change when new games are added. `phase_code` / `group` say which
    stage the game belongs to (RS-FR group A-D, RS-SR group E-F, then the play-offs).
    Play-off games whose teams are not known yet keep FIBA's placeholder ("1st of group E").
    """
    sched = RAW / "games.json"
    if not sched.exists():
        raise SystemExit("games.json missing - run src/scrapers/fiba_scraper.py first.")
    rows = []
    scores = games.set_index("game_id")
    start = first_round_order()
    for g in json.loads(sched.read_text()):
        if g.get("statusCode") not in ("VALID", "INIT") or g.get("isPostponed") or not in_scope(g, start):
            continue
        r = g.get("round") or {}
        gid = str(g["gameId"])
        played = g.get("statusCode") == "VALID" and g.get("liveGameStatus") == 999 and gid in scores.index
        ta, tb = g.get("teamA") or {}, g.get("teamB") or {}
        code = str(g.get("groupPairingCode") or "")
        when = pd.Timestamp(g["gameDateTime"])
        rows.append({
            "phase": r.get("roundName"), "phase_code": r.get("roundCode"), "phase_order": r.get("roundOrder"),
            "group": code if code.isalpha() else None, "pairing": None if code.isalpha() else code,
            "date": when.strftime("%Y-%m-%d %H:%M"), "game_id": gid,
            "home": (ta.get("officialName") or g.get("teamAFrom") or "TBD").upper(),
            "home_id": str(ta["organisationId"]) if ta.get("organisationId") else None,
            "away": (tb.get("officialName") or g.get("teamBFrom") or "TBD").upper(),
            "away_id": str(tb["organisationId"]) if tb.get("organisationId") else None,
            "home_pts": scores.loc[gid, "home_pts"] if played else None,
            "away_pts": scores.loc[gid, "away_pts"] if played else None,
            "played": played,
            "scheduled": None if played else when.strftime(
                "%a %d %b %Y %H:%M" if g.get("hasTimeGameDateTime", True) else "%a %d %b %Y"),
        })
    cal = pd.DataFrame(rows).sort_values(["date", "game_id"])
    for c in ("home_pts", "away_pts"):
        cal[c] = pd.to_numeric(cal[c], errors="coerce").astype("Int64")
    d = pd.to_datetime(cal["date"])
    week = d.dt.isocalendar().year * 100 + d.dt.isocalendar().week
    cal.insert(0, "round", week.rank(method="dense").astype(int))
    cal.to_csv(OUT / "calendar.csv", index=False)
    missing = set(games["game_id"]) - set(cal["game_id"])
    print(f"calendar: {len(cal)} games ({int(cal['played'].sum())} played, {int((~cal['played']).sum())} to play)"
          + (f"; WARNING {len(missing)} parsed games not in the schedule: {sorted(missing)}" if missing else ""))


if __name__ == "__main__":
    main()

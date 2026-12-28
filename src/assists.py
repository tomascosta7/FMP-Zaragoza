"""Assists of the season, each linked to the basket it created (passer -> scorer).

Source: the official play-by-play. An assist is its own line, so it is matched to a made shot (or a made free throw)
of the same team, on the same clock, by a different player. An assist that cannot be matched stays in the table with an
empty scorer: it still counts for the passer, and coverage() says how many there are.
"""
from __future__ import annotations

from functools import lru_cache

import pandas as pd

import team_data as td


def _link(p: pd.DataFrame) -> list[dict]:
    """One game. `p` has the lines in official order."""
    act, team, clock, lic = p["action"].tolist(), p["idTeam"].tolist(), p["elapsed_s"].tolist(), p["idLicense"].tolist()
    text, num, q = p["text"].fillna("").tolist(), p["num"].tolist(), p["quarter"].tolist()
    used, out = set(), []
    for i, a in enumerate(act):
        if a != "assist":
            continue
        near = sorted((j for j in range(max(0, i - 12), min(len(act), i + 13))
                       if j != i and clock[j] == clock[i] and q[j] == q[i] and team[j] == team[i]
                       and lic[j] != lic[i] and "ANOTADO" in text[j]), key=lambda j: abs(j - i))
        hit = next((j for kind in ("shoot", "fthrow") for j in near if act[j] == kind and j not in used), None)
        if hit is not None:
            used.add(hit)
        kind = None if hit is None else "ft" if act[hit] == "fthrow" else "3pt" if "TIRO DE 3" in text[hit] else "2pt"
        out.append({"game_id": p["game_id"].iat[0], "team_id": team[i], "quarter": q[i], "elapsed_s": clock[i],
                    "passer": lic[i], "scorer": None if hit is None else lic[hit], "kind": kind,
                    "shot_num": None if hit is None else num[hit]})
    return out


def load(comp: str) -> pd.DataFrame:
    return _load(comp, td._stamp(comp))


@lru_cache(maxsize=4)
def _load(comp: str, _stamp: float) -> pd.DataFrame:
    cols = ["game_id", "num", "text", "quarter", "idLicense", "idTeam", "action", "elapsed_s"]
    rows: list[dict] = []
    for f in sorted(td._data(comp).glob("*_pbp.csv")):
        rows += _link(pd.read_csv(f, usecols=cols, dtype=str))
    a = pd.DataFrame(rows)
    # where the basket was scored: joined by game and play number, never by name
    s = td.load(comp)[4]
    s = s.assign(shot_num=s["pbp_num"].astype(str).str.split(".").str[0])[["game_id", "shot_num", "cx", "cy", "zone"]]
    a = a.merge(s.drop_duplicates(["game_id", "shot_num"]), on=["game_id", "shot_num"], how="left")
    a["pts"] = a["kind"].map({"3pt": 3, "2pt": 2})  # points of free throws after an assist are not counted here
    return a


def coverage(comp: str) -> dict:
    a = load(comp)
    return {"assists": len(a), "with_scorer": int(a["scorer"].notna().sum()), "with_place": int(a["cx"].notna().sum()),
            "kinds": a["kind"].value_counts(dropna=False).to_dict()}


if __name__ == "__main__":
    for c in td.COMPETITIONS:
        print(c, coverage(c))

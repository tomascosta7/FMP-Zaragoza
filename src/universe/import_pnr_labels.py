"""Import the hand-made pick-and-roll labels (Excel) into the universe table manual_labels.

Input : data/manual/pnr_labels_<game>.xlsx (sheets Labels and Possessions). Never modified.
Output: manual_labels.parquet of the game. Rows of these label types are replaced, any other type is kept:
  - pnr_coverage    ball screens and hand-offs. value = big's coverage; on-ball defender route in players_json.
  - offball_screen  stagger, iverson, pin down... kept, but not used to score the coverage detector.
  - pnr_not_set     screens called but never set (kept out of every score).
  - pnr_watched     possessions watched to the end: a watched possession without a ball screen is a true negative.
Words typed in the sheet are normalised (yes -> sure, reepick -> re-screen...); the original text stays in `raw`.

Usage: python src/universe/import_pnr_labels.py FEB_2522854 [--labeller "Tomas Costa"]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from schema import SCHEMA_VERSION, SEASON  # noqa: E402

PROCESSED = ROOT / "data" / "zaragoza_universe" / f"season={SEASON}" / "processed"
TYPES = {"screen": "screen", "screen (reepick)": "re-screen", "handoff": "handoff", "ghost": "ghost", "horns": "horns",
         "spanish": "spain", "spain": "spain", "stagger": "stagger", "iversson": "iverson", "iverson": "iverson",
         "pin down": "pin-down", "pin-down": "pin-down",
         "reepick": "re-screen", "re-screen": "re-screen", "back screen": "back screen", "duplo bloqueio": "double screen"}
OFF_BALL = {"stagger", "iverson", "pin-down", "back screen"}
ACTIONS = {"roll", "short roll", "pop", "slip", "other"}
MINE = ["pnr_coverage", "offball_screen", "pnr_watched", "pnr_not_set"]
NOT_SET = "nem existir"                      # note used when the screen was called but never happened


def shirts(v) -> list[str]:
    if pd.isna(v):
        return []
    return [str(int(v))] if isinstance(v, (int, float)) else re.findall(r"\d+", str(v))   # 4.0 -> 4, "5 e 7" -> 5, 7


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("game")
    ap.add_argument("--labeller", default="Tomas Costa")
    a = ap.parse_args()
    game = PROCESSED / "games" / f"game_id={a.game}"
    book = ROOT / "data" / "manual" / f"pnr_labels_{a.game}.xlsx"
    lab = pd.read_excel(book, sheet_name="Labels", header=3)
    lab.columns = [str(c).strip() for c in lab.columns]
    lab = lab[lab["Poss"].notna()]
    watched = pd.read_excel(book, sheet_name="Possessions", header=3).query("`Watched?` == 'yes'")["Poss"].astype(int)
    poss = pd.read_parquet(game / "possessions.parquet")
    ros = pd.read_parquet(PROCESSED / "catalog" / "rosters.parquet").query("game_id == @a.game")
    ids = {(int(t), str(j)): int(p) for t, j, p in zip(ros["team_id"], ros["jersey"], ros["player_id"])}
    anchors = pd.read_parquet(game / "video_anchors.parquet").sort_values("video_time_ms")
    teams = [int(t) for t in poss["team_id"].unique()]
    base = {"schema_version": SCHEMA_VERSION, "season": SEASON, "game_id": a.game, "labeller": a.labeller}
    rows, warns = [], []
    for _, r in lab.iterrows():
        n = int(r["#"])
        p = poss.iloc[int(r["Poss"]) - 1]
        off = int(p["team_id"])
        de = next(t for t in teams if t != off)
        raw_type = str(r["Type"]).strip().lower()
        kind = TYPES.get(raw_type)
        if kind is None:
            warns.append(f"row {n}: unknown type '{r['Type']}'")
            kind = raw_type
        action = str(r["Screener action"]).strip().lower()
        action = re.sub(r"\s*\(.*\)$", "", action) if not action[:1].isdigit() else action       # "pop (reepick)" -> pop
        action_ok = action if action in ACTIONS else {"no action": "other"}.get(action)
        if action_ok is None and action.startswith(("reepick", "re-screen")):
            action_ok = "re-screen"
        if action_ok is None:
            warns.append(f"row {n}: unknown screener action '{r['Screener action']}'")

        def who(col, team):
            out = []
            for s in shirts(r[col]):
                if (team, s) not in ids:
                    warns.append(f"row {n}: {col} {s} is not in the roster")
                out.append({"shirt": s, "player_id": ids.get((team, s))})
            return out

        ms = (int(r["Video min"]) * 60 + int(r["Video sec"])) * 1000.0
        info = {"possession_id": str(p["possession_id"]), "type": kind,
                "handler": who("Ball handler no.", off), "screeners": who("Screener no.", off),
                "handler_defender": who("Handler defender no.", de), "screener_defenders": who("Screener defender no.", de),
                "route": str(r["On-ball defender"]), "coverage": str(r["Big's coverage"]), "screener_action": action_ok,
                "sure": str(r["Sure?"]).strip().lower() in ("sure", "yes"),
                "raw": {"type": str(r["Type"]), "screener_action": str(r["Screener action"])}}
        rows.append({**base, "label_id": f"{a.game}_PNR{n:03d}", "start_video_ms": ms,
                     "label_type": ("pnr_not_set" if NOT_SET in str(r["Note"]) else
                                    "offball_screen" if kind in OFF_BALL else "pnr_coverage"),
                     "elapsed_s": float(np.interp(ms, anchors["video_time_ms"], anchors["elapsed_s"])),
                     "players_json": json.dumps(info, ensure_ascii=False), "value": str(r["Big's coverage"]),
                     "note": None if pd.isna(r["Note"]) else str(r["Note"]).strip()})
    for n in watched:
        p = poss.iloc[n - 1]
        rows.append({**base, "label_id": f"{p['possession_id']}_WATCHED", "label_type": "pnr_watched",
                     "start_video_ms": p["start_video_ms"], "end_video_ms": p["end_video_ms"],
                     "elapsed_s": p["start_elapsed_s"], "value": "yes",
                     "players_json": json.dumps({"possession_id": str(p["possession_id"])})})
    f = game / "manual_labels.parquet"
    old = pd.read_parquet(f)
    new = pd.DataFrame(rows).reindex(columns=old.columns).astype(old.dtypes.to_dict())
    keep = old[~old["label_type"].isin(MINE)]
    out = pd.concat([keep, new], ignore_index=True) if len(keep) else new
    assert out["label_id"].is_unique
    out.to_parquet(f, index=False)
    print(out["label_type"].value_counts().to_string())
    missing = sorted(set(lab["Poss"].astype(int)) - set(watched))
    if missing:
        warns.append(f"possessions with labels but not marked as watched: {missing}")
    print("\n".join(["Warnings:"] + warns) if warns else "No warnings")


if __name__ == "__main__":
    main()

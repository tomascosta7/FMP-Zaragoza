"""
Convert raw FEB Livescore JSON into clean CSVs.

Input : data/raw/feb/<game_id>/{BoxScore,KeyFacts,ShotChart}.json
Output: data/processed/feb/<game_id>_pbp.csv
        data/processed/feb/<game_id>_shots.csv
        data/processed/feb/<game_id>_boxscore.csv
        data/processed/feb/games.csv   (one row per game, updated)

Usage:
    python src/parse_feb.py 2522866 [...]      # specific games
    python src/parse_feb.py --all              # every game in data/raw/feb
"""
import argparse
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw" / "feb"
OUT_DIR = ROOT / "data" / "processed" / "feb"

PERIOD_LEN_S = {"regular": 600, "ot": 300}  # 4 x 10 min, OT 5 min
NUMBER_KEYS = ("no", "dorsal", "number", "num", "shirt", "jersey")


# ---------------------------------------------------------------- helpers
def load(game_id: str, name: str) -> dict | None:
    f = RAW_DIR / game_id / f"{name}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def clock_to_s(clock: str | None) -> float | None:
    if not clock or ":" not in str(clock):
        return None
    m, s = str(clock).split(":")[:2]
    return int(m) * 60 + float(s)


def elapsed_s(quarter, clock) -> float | None:
    """Seconds since tip-off, from period number and remaining clock."""
    try:
        q = int(quarter)
    except (TypeError, ValueError):
        return None
    rem = clock_to_s(clock)
    if rem is None:
        return None
    if q <= 4:
        return (q - 1) * PERIOD_LEN_S["regular"] + PERIOD_LEN_S["regular"] - rem
    return 4 * PERIOD_LEN_S["regular"] + (q - 5) * PERIOD_LEN_S["ot"] + PERIOD_LEN_S["ot"] - rem


def team_index(header: dict) -> pd.DataFrame:
    rows = []
    for i, t in enumerate(header.get("TEAM", [])):
        rows.append({"team_idx": i, "team_id": str(t.get("id")), "team_name": t.get("name"),
                     "team_code": t.get("teamCode"), "pts": t.get("pts")})
    return pd.DataFrame(rows)


def jersey_key(players: list[dict]) -> str | None:
    if not players:
        return None
    keys = {k.lower(): k for k in players[0]}
    for cand in NUMBER_KEYS:
        if cand in keys:
            return keys[cand]
    return None


# ---------------------------------------------------------------- parsers
def parse_meta(game_id: str, data: dict) -> dict:
    h = data.get("HEADER", {})
    teams = h.get("TEAM", [{}, {}])
    return {
        "game_id": game_id,
        "competition": h.get("competition"),
        "round": h.get("round"),
        "start_time": h.get("starttime"),
        "venue": h.get("field") or h.get("place"),
        "home_id": teams[0].get("id"), "home": teams[0].get("name"), "home_pts": teams[0].get("pts"),
        "away_id": teams[1].get("id"), "away": teams[1].get("name"), "away_pts": teams[1].get("pts"),
        "status": h.get("statusText") or h.get("status"),
    }


def parse_pbp(game_id: str, kf: dict) -> pd.DataFrame:
    lines = kf.get("PLAYBYPLAY", {}).get("LINES", [])
    df = pd.DataFrame(lines)
    if df.empty:
        return df
    df = df.drop(columns=[c for c in ("logo",) if c in df.columns])
    df["num"] = pd.to_numeric(df["num"], errors="coerce")
    df = df.sort_values("num").reset_index(drop=True)
    df = df[df["deleted"].isna() | (df["deleted"].astype(str).isin(["", "0", "false", "False"]))]

    teams = team_index(kf.get("HEADER", {}))
    df["idTeam"] = df["idTeam"].astype("string")
    df = df.merge(teams[["team_id", "team_name", "team_idx"]], how="left", left_on="idTeam", right_on="team_id")
    df = df.drop(columns="team_id")

    df["quarter"] = pd.to_numeric(df["quarter"], errors="coerce").astype("Int64")
    df["clock_s"] = df["time"].map(clock_to_s)
    df["elapsed_s"] = [elapsed_s(q, t) for q, t in zip(df["quarter"], df["time"])]
    for c in ("scoreA", "scoreB"):
        df[c] = pd.to_numeric(df[c], errors="coerce").ffill().fillna(0).astype(int)
    df.insert(0, "game_id", game_id)
    return df.reset_index(drop=True)


def parse_shots(game_id: str, sc: dict, header: dict) -> pd.DataFrame:
    block = sc.get("SHOTCHART", {})
    shots = pd.DataFrame(block.get("SHOTS", []))
    if shots.empty:
        return shots
    shots = shots.rename(columns={"m": "made", "t": "time", "player": "jersey", "team": "team_idx"})
    for c in ("made", "team_idx", "quarter"):
        shots[c] = pd.to_numeric(shots[c], errors="coerce").astype("Int64")
    for c in ("x", "y"):
        shots[c] = pd.to_numeric(shots[c], errors="coerce")

    teams = team_index(header)
    shots = shots.merge(teams[["team_idx", "team_id", "team_name"]], how="left", on="team_idx")

    # map jersey -> player name/id using the shot-chart roster (if it has a jersey field)
    roster = []
    for i, t in enumerate(block.get("TEAM", [])):
        players = t.get("PLAYER", [])
        jk = jersey_key(players)
        for p in players:
            roster.append({"team_idx": i, "jersey": str(p.get(jk)) if jk else None,
                           "player_id": p.get("id"), "player_name": p.get("name")})
    roster = pd.DataFrame(roster)
    if not roster.empty and roster["jersey"].notna().any():
        roster["team_idx"] = roster["team_idx"].astype("Int64")
        shots["jersey"] = shots["jersey"].astype(str)
        shots = shots.merge(roster, how="left", on=["team_idx", "jersey"])

    shots["elapsed_s"] = [elapsed_s(q, t) for q, t in zip(shots["quarter"], shots["time"])]
    shots.insert(0, "game_id", game_id)
    return shots


def link_shots_to_pbp(shots: pd.DataFrame, pbp: pd.DataFrame) -> pd.DataFrame:
    """Attach the play-by-play line number (pbp_num) to each shot: same team, period and clock,
    in order of appearance."""
    if shots.empty or pbp.empty:
        return shots
    fga = pbp[pbp["action"] == "shoot"].copy()
    fga["k"] = fga.groupby(["team_idx", "quarter", "time"]).cumcount()
    s = shots.copy()
    s["_order"] = range(len(s))
    s = s.sort_values(["quarter", "elapsed_s", "_order"])
    s["k"] = s.groupby(["team_idx", "quarter", "time"]).cumcount()
    s = s.merge(fga[["team_idx", "quarter", "time", "k", "num", "text"]]
                .rename(columns={"num": "pbp_num", "text": "pbp_text"}),
                how="left", on=["team_idx", "quarter", "time", "k"])
    return s.sort_values("_order").drop(columns=["k", "_order"]).reset_index(drop=True)


def parse_boxscore(game_id: str, bs: dict) -> pd.DataFrame:
    rows = []
    for t in bs.get("BOXSCORE", {}).get("TEAM", []):
        for p in t.get("PLAYER", []):
            row = {k: v for k, v in p.items() if not isinstance(v, (dict, list))}
            row.update({"game_id": game_id, "team_id": t.get("id"), "team_name": t.get("name")})
            rows.append(row)
    df = pd.DataFrame(rows)
    if not df.empty:
        df = df[["game_id", "team_id", "team_name"] + [c for c in df.columns
                                                       if c not in ("game_id", "team_id", "team_name")]]
    return df


# ---------------------------------------------------------------- main
def process(game_id: str) -> dict | None:
    bs, kf, sc = load(game_id, "BoxScore"), load(game_id, "KeyFacts"), load(game_id, "ShotChart")
    base = bs or kf or sc
    if base is None:
        print(f"[{game_id}] no raw data — run the scraper first")
        return None
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    meta = parse_meta(game_id, base)

    pbp = parse_pbp(game_id, kf) if kf else pd.DataFrame()
    shots = parse_shots(game_id, sc, base.get("HEADER", {})) if sc else pd.DataFrame()
    shots = link_shots_to_pbp(shots, pbp)
    box = parse_boxscore(game_id, bs) if bs else pd.DataFrame()

    pbp.to_csv(OUT_DIR / f"{game_id}_pbp.csv", index=False)
    shots.to_csv(OUT_DIR / f"{game_id}_shots.csv", index=False)
    box.to_csv(OUT_DIR / f"{game_id}_boxscore.csv", index=False)

    # sanity checks
    n_fga_pbp = int((pbp["action"] == "shoot").sum()) if not pbp.empty else 0
    n_linked = int(shots["pbp_num"].notna().sum()) if "pbp_num" in shots else 0
    print(f"[{game_id}] {meta['home']} {meta['home_pts']} - {meta['away_pts']} {meta['away']}")
    print(f"   play-by-play: {len(pbp)} lines | shots in chart: {len(shots)} | "
          f"shots in pbp: {n_fga_pbp} | linked: {n_linked}/{len(shots)} | box score rows: {len(box)}")
    if not pbp.empty:
        last = pbp.iloc[-1]
        print(f"   final score in pbp: {last['scoreA']}-{last['scoreB']}")
        print("   actions:", pbp["action"].value_counts().to_dict())
    if not shots.empty and "player_name" not in shots:
        print("   note: could not map shot jersey -> player name (roster has no jersey field yet)")
    return meta


def main() -> None:
    ap = argparse.ArgumentParser(description="Parse raw FEB JSON into CSVs.")
    ap.add_argument("game_ids", nargs="*")
    ap.add_argument("--all", action="store_true", help="parse every game found in data/raw/feb")
    args = ap.parse_args()
    ids = sorted(p.name for p in RAW_DIR.iterdir() if p.is_dir()) if args.all else args.game_ids
    if not ids:
        ap.error("give game IDs or --all")

    metas = [m for gid in ids if (m := process(gid))]
    update_games_csv(metas)


def update_games_csv(metas: list[dict]) -> None:
    """Add/replace these games in data/processed/feb/games.csv."""
    if not metas:
        return
    games_csv = OUT_DIR / "games.csv"
    new = pd.DataFrame(metas).astype(str)
    if games_csv.exists():
        old = pd.read_csv(games_csv, dtype=str)
        new = pd.concat([old[~old["game_id"].isin(new["game_id"])], new])
    new.sort_values("game_id").to_csv(games_csv, index=False)
    print(f"\ngames.csv: {len(new)} games")


if __name__ == "__main__":
    main()

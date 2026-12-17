"""Team / player data for the analysis app (no UI code: used by the Flask API).

Data loading for the React + Flask app, cached with lru_cache instead of st.cache_data.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd

from metrics import season_table
from shots import add_court_coords

ROOT = Path(__file__).resolve().parents[1]
COMPETITIONS = {  # label -> (data folder, calendar file, data source)
    "LF Endesa": ("feb", "calendar_2026.csv", "FEB Livescore"),
    "EuroLeague Women": ("fiba", "calendar.csv", "FIBA (fiba.basketball)"),
}
DEFAULT_TEAM = "CASADEMONT ZARAGOZA"


def _data(comp: str) -> Path:
    return ROOT / "data" / "processed" / COMPETITIONS[comp][0]


def _stamp(comp: str) -> float:
    """Changes when the processed data changes, so the caches refresh without a restart."""
    p = _data(comp) / "possessions.csv"
    return p.stat().st_mtime if p.exists() else 0.0


def load(comp: str):
    return _load(comp, _stamp(comp))


@lru_cache(maxsize=4)
def _load(comp: str, _stamp: float):
    DATA = _data(comp)
    cal_file = COMPETITIONS[comp][1]
    games = pd.read_csv(DATA / "games.csv", dtype=str)
    tg = pd.read_csv(DATA / "team_games.csv", dtype={"game_id": str})
    poss = pd.read_csv(DATA / "possessions.csv", dtype={"game_id": str, "off_lineup": str, "def_lineup": str})
    players = pd.read_csv(DATA / "players.csv", dtype={"license": str})
    cal = pd.read_csv(DATA / cal_file, dtype={"game_id": str})
    shots = pd.concat([pd.read_csv(f, dtype={"game_id": str}) for f in sorted(DATA.glob("*_shots.csv"))],
                      ignore_index=True)
    shots = add_court_coords(shots)
    # every shot gets the shooter's licence from its play-by-play line (game_id + pbp_num): joins by ID,
    # never by name (FEB names in the shot chart can carry trailing spaces). The name shown is then the
    # one of players.csv, so the same player has one spelling everywhere.
    pbp = pd.concat([pd.read_csv(f, usecols=["game_id", "num", "idLicense"], dtype=str)
                     for f in sorted(DATA.glob("*_pbp.csv"))], ignore_index=True)
    lic = pbp.dropna().drop_duplicates(["game_id", "num"]).set_index(["game_id", "num"])["idLicense"]
    shots["license"] = [lic.get((g, str(n).split(".")[0])) for g, n in zip(shots["game_id"], shots["pbp_num"])]
    name_of = players.drop_duplicates("license").set_index("license")["player"]
    shots["player_name"] = shots["license"].map(name_of).fillna(shots["player_name"].astype(str).str.strip())
    rounds = cal.set_index("game_id")["round"].to_dict()
    tg["round"] = tg["game_id"].map(rounds)
    shots["round"] = shots["game_id"].map(rounds)
    # one row per player AND team (a player who changed team mid-season, e.g. M. Fasoula from
    # Athinaikos to USK Praha, belongs to both); the team comes from her games, the name from players.csv
    pg_file = DATA / "player_games.csv"
    if pg_file.exists():
        pg = pd.read_csv(pg_file, usecols=["license", "team_id"], dtype=str).drop_duplicates()
        tname = tg.drop_duplicates("team_id").assign(team_id=lambda d: d["team_id"].astype(str)).set_index("team_id")["team"]
        names = players.drop_duplicates("license").set_index("license")["player"]
        extra = pg.assign(player=pg["license"].map(names), team=pg["team_id"].map(tname)).dropna()
        players = (pd.concat([players, extra[players.columns]], ignore_index=True)
                   .drop_duplicates(["license", "team"]).reset_index(drop=True))
    players["number"] = players["license"].map(jersey_numbers(DATA))
    scope = competition_teams(comp)
    if scope:  # EuroLeague Women: only the teams still in the competition (lists, rankings, league averages)
        # opponents' rows stay (they hold the opponent stats of every game); `in_comp` marks the
        # competition teams and metrics.season_table keeps only those
        tg["in_comp"] = tg["team"].isin(scope)
        players = players[players["team"].isin(scope)].reset_index(drop=True)
    return games, tg, poss, players, shots


def competition_teams(comp: str) -> set[str]:
    """EuroLeague Women: the teams of the latest group stage in the FIBA schedule (12 in the Second
    Round). The qualifiers are not in the data at all (parse_fiba.py); the teams knocked out in the
    First Round only appear as opponents (game logs, First Round standings). LF Endesa: no filter."""
    if comp != "EuroLeague Women":
        return set()
    cal = load_calendar(comp)
    if "phase_order" not in cal.columns:
        return set()
    g = cal[cal["group"].notna()].assign(_o=pd.to_numeric(cal["phase_order"], errors="coerce"))
    last = g[g["_o"] == g["_o"].max()]
    return set(last["home"]) | set(last["away"])


@lru_cache(maxsize=4)
def _all_team_games(comp: str, _stamp: float) -> pd.DataFrame:
    """Every team-game, eliminated teams included (for the standings of earlier stages)."""
    tg = pd.read_csv(_data(comp) / "team_games.csv", dtype={"game_id": str})
    rounds = load_calendar(comp).set_index("game_id")["round"].to_dict()
    tg["round"] = tg["game_id"].map(rounds)
    return tg


def jersey_numbers(DATA: Path) -> dict:
    """Licence -> shirt number, from the FEB box scores (FIBA data has no numbers: initials only)."""
    box = sorted(DATA.glob("*_boxscore.csv"))
    if not box:
        return {}
    b = pd.concat([pd.read_csv(f, usecols=["id", "no"], dtype=str) for f in box]).dropna()
    pbp = pd.concat([pd.read_csv(f, usecols=["idPlayer", "idLicense"], dtype=str)
                     for f in sorted(DATA.glob("*_pbp.csv"))]).dropna().drop_duplicates()
    m = pbp.merge(b.drop_duplicates(), left_on="idPlayer", right_on="id")
    return m.groupby("idLicense")["no"].agg(lambda x: x.mode().iat[0]).to_dict()


@lru_cache(maxsize=4)
def _calendar(comp: str, _stamp: float) -> pd.DataFrame:
    cal = pd.read_csv(_data(comp) / COMPETITIONS[comp][1], dtype=str)
    cal["played"] = cal["played"].astype(str).str.lower() == "true"
    cal["date"] = pd.to_datetime(cal["date"], errors="coerce")
    return cal


def load_calendar(comp: str) -> pd.DataFrame:
    return _calendar(comp, _stamp(comp))


def load_games(comp: str) -> pd.DataFrame:
    return load(comp)[0]


def norm(t) -> str:
    return " ".join(str(t).upper().split())


PHASE_NAMES = {"RS-FR": "First Round", "RS-SR": "Second Round"}


def standings_phases(comp: str, team: str = DEFAULT_TEAM) -> list[dict]:
    """Group stages the team plays in (latest first). EuroLeague Women only; LF Endesa has one table.

    key = "<phase_code>:<group>", e.g. "RS-SR:E".
    """
    if comp != "EuroLeague Women":
        return []
    cal = load_calendar(comp)
    if "phase_code" not in cal.columns:
        return []
    g = cal[cal["group"].notna() & ((cal["home"] == team) | (cal["away"] == team))]
    g = g.assign(_o=pd.to_numeric(g["phase_order"], errors="coerce"))
    out = g.drop_duplicates(["phase_code", "group"]).sort_values("_o", ascending=False)
    return [{"key": f"{r.phase_code}:{r.group}",
             "label": f"{PHASE_NAMES.get(r.phase_code, r.phase)} · Group {r.group}"} for r in out.itertuples()]


def standings(comp: str, team: str = DEFAULT_TEAM, phase: str | None = None):
    """League table from our own team-game data.

    EuroLeague Women: the table of one group stage (default: the latest one the team plays in).
    In the Second Round the games between teams that were already in the same First Round group
    are carried over, as in the official EuroLeague Women standings: the table counts every
    regular-season game played between the teams of the group.
    """
    tg = _all_team_games(comp, _stamp(comp))
    t, title = tg, f"{comp} · regular season"
    phases = standings_phases(comp, team)
    if phases:
        keys = [p["key"] for p in phases]
        key = phase if phase in keys else keys[0]
        code, grp = key.split(":")
        cal = load_calendar(comp)
        cal = cal.assign(_o=pd.to_numeric(cal["phase_order"], errors="coerce"))
        stage = cal[(cal["phase_code"] == code) & (cal["group"] == grp)]
        teams = set(stage["home"]) | set(stage["away"])
        upto = stage["_o"].max()
        rs = cal[cal["phase_code"].astype(str).str.startswith("RS") & (cal["_o"] <= upto)
                 & cal["home"].isin(teams) & cal["away"].isin(teams)]
        t = tg[tg["game_id"].isin(rs["game_id"])]
        label = next(p["label"] for p in phases if p["key"] == key)
        title = f"EuroLeague Women · {label}" + (" · incl. games carried over from the First Round"
                                                  if code != "RS-FR" else "")
    s = season_table(t)
    agg = t.groupby("team").agg(pf=("pts", "sum"), pa=("opp_pts", "sum"))
    form = (t.assign(_o=pd.to_numeric(t["round"], errors="coerce")).sort_values("_o")
            .groupby("team")["win"].apply(lambda w: "".join("W" if x else "L" for x in w.tail(5))))
    out = pd.DataFrame({"team": s.index, "G": s["G"], "W": s["W"], "L": s["L"]}, index=s.index)
    out["win_pct"] = 100 * out["W"] / out["G"]
    out["diff"] = (agg["pf"] - agg["pa"]) / out["G"]
    out["net"] = s["Net"]
    out["last5"] = form
    out = out.sort_values(["win_pct", "diff"], ascending=False)
    out.insert(0, "pos", range(1, len(out) + 1))
    return out.reset_index(drop=True), title


def next_games(comp: str, team: str = DEFAULT_TEAM, n: int = 4) -> pd.DataFrame:
    cal = load_calendar(comp)
    up = cal[~cal["played"] & ((cal["home"] == team) | (cal["away"] == team))].sort_values("date").head(n).copy()
    up["home_game"] = up["home"] == team
    up["opp"] = up["away"].where(up["home_game"], up["home"])
    return up


@lru_cache(maxsize=4)
def _player_games(comp: str, _stamp: float) -> pd.DataFrame:
    import player_stats
    data = _data(comp)
    f = data / "player_games.csv"
    if not f.exists() or f.stat().st_mtime < (data / "possessions.csv").stat().st_mtime:
        player_stats.build(COMPETITIONS[comp][0])
    return pd.read_csv(f, dtype={"game_id": str, "license": str, "team_id": str})


def load_player_games(comp: str) -> pd.DataFrame:
    return _player_games(comp, _stamp(comp))


@lru_cache(maxsize=4)
def _player_table(comp: str, _stamp: float) -> pd.DataFrame:
    import player_stats
    _, tg, _, players, _ = load(comp)
    pg = load_player_games(comp)
    comp_ids = tg.loc[tg["in_comp"], "team_id"] if "in_comp" in tg else tg["team_id"]
    pg = pg[pg["team_id"].astype(str).isin(comp_ids.astype(str))]  # competition teams only
    sp = player_stats.season_players(pg)
    names = players.drop_duplicates("license").set_index("license")
    tid = tg.drop_duplicates("team_id").assign(team_id=lambda d: d["team_id"].astype(str)).set_index("team_id")["team"]
    sp["player"] = sp["license"].map(names["player"])
    sp["team"] = sp["team_id"].astype(str).map(tid)
    sp["number"] = sp["license"].map(names["number"])
    return sp.sort_values("min", ascending=False).drop_duplicates("license").reset_index(drop=True)


def player_table(comp: str) -> pd.DataFrame:
    return _player_table(comp, _stamp(comp))

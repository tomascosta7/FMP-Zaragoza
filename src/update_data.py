"""
Automatic data update (LF Endesa + EuroLeague Women).

One run does every step, in order, and only downloads what is missing:
  1. LF Endesa: calendar + every played game not downloaded yet (FEB Livescore) -> CSV
  2. EuroLeague Women: schedule + every played game not downloaded yet (fiba.basketball) -> CSV
  3. Validation of each NEW game: files present and final score of the play-by-play = official score.
     A game that fails is moved to data/quarantine/<comp>/ and left out of the metrics (reported).
  4. Possessions, team-game stats and lineups (possessions.py) for both competitions
  5. Player box scores (player_stats.py) + check against the official FEB box score
  6. Checks of the new games (possessions per team-game, own vs opponent, shots vs play-by-play)
  7. Image checklist: new players / teams without photo
Writes a dated report to data/update_log/<YYYY-MM-DD_HHMM>.md (+ latest.md) and shows a macOS
notification with the summary.

Usage (from the project folder):
    python src/update_data.py              # normal run (what the daily schedule runs)
    python src/update_data.py --no-download   # only re-process the data already on disk

Scheduled every day at 08:00 by tools/install_daily_update.sh (macOS launchd).
"""
import argparse
import datetime as dt
import fcntl
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
PROC = ROOT / "data" / "processed"
RAW_FEB = ROOT / "data" / "raw" / "feb"
RAW_FIBA = ROOT / "data" / "raw" / "fiba" / "euroleague-women-26-27"
LOG_DIR = ROOT / "data" / "update_log"
QUAR = ROOT / "data" / "quarantine"
COMPS = {"feb": "LF Endesa", "fiba": "EuroLeague Women"}


# ---------------------------------------------------------------- helpers
class Report:
    def __init__(self):
        self.started = dt.datetime.now()
        self.lines, self.steps, self.problems = [], [], []

    def step(self, name, ok, secs, tail=""):
        self.steps.append((name, ok, secs))
        if not ok:
            self.problems.append(f"step failed: {name}")
        if tail:
            self.lines.append(f"\n### {name}\n```\n{tail.strip()}\n```")

    def text(self):
        out = [f"# Data update — {self.started:%Y-%m-%d %H:%M}", "", "| step | result | time |", "|---|---|---|"]
        out += [f"| {n} | {'OK' if ok else 'FAILED'} | {s:.0f} s |" for n, ok, s in self.steps]
        out += self.lines
        out += ["", "## Problems" if self.problems else "## Problems: none"]
        out += [f"- {p}" for p in self.problems]
        return "\n".join(out) + "\n"


def run(rep, name, args, timeout=3600):
    t0 = time.time()
    try:
        r = subprocess.run([PY, *args], cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        out, ok = (r.stdout + r.stderr), r.returncode == 0
    except subprocess.TimeoutExpired:
        out, ok = "timeout", False
    lines = out.strip().splitlines()
    rep.step(name, ok, time.time() - t0, "\n".join(lines[-25:]))
    return ok


def game_ids(comp):
    return {f.name.split("_")[0] for f in (PROC / comp).glob("*_pbp.csv")}


def raw_ids():
    feb = {d.name for d in RAW_FEB.iterdir() if d.is_dir() and d.name.isdigit()} if RAW_FEB.exists() else set()
    fiba = {f.stem for f in RAW_FIBA.glob("*.json") if f.stem.isdigit()} if RAW_FIBA.exists() else set()
    return feb, fiba


def validate_scores(comp, ids):
    """Final score of the play-by-play must equal the official score. Returns {game_id: reason}."""
    bad = {}
    games = pd.read_csv(PROC / comp / "games.csv", dtype={"game_id": str}).set_index("game_id")
    for gid in ids:
        pbp, shots = PROC / comp / f"{gid}_pbp.csv", PROC / comp / f"{gid}_shots.csv"
        if not pbp.exists() or not shots.exists():
            bad[gid] = "missing pbp/shots CSV"
            continue
        if gid not in games.index:
            bad[gid] = "not in games.csv"
            continue
        p = pd.read_csv(pbp, usecols=["scoreA", "scoreB"])
        if p.empty:
            bad[gid] = "empty play-by-play"
            continue
        a, b = int(p["scoreA"].max()), int(p["scoreB"].max())
        r = games.loc[gid]
        if (a, b) != (int(r["home_pts"]), int(r["away_pts"])):
            bad[gid] = f"pbp score {a}-{b} vs official {r['home_pts']}-{r['away_pts']}"
    return bad


def quarantine(comp, gid):
    dest = QUAR / comp
    dest.mkdir(parents=True, exist_ok=True)
    for f in (PROC / comp).glob(f"{gid}_*.csv"):
        shutil.move(str(f), dest / f.name)


def checks_new(comp, ids):
    """Report-only checks of the new games (known source issues do not block a game)."""
    notes = []
    if not ids:
        return notes
    tg = pd.read_csv(PROC / comp / "team_games.csv", dtype={"game_id": str})
    tg = tg[tg["game_id"].isin(ids)]
    for _, r in tg.iterrows():
        if not 55 <= r["poss"] <= 95:
            notes.append(f"{comp} {r['game_id']} {r['team']}: {r['poss']} possessions (unusual)")
        if abs(r["poss"] - r["opp_poss"]) > 3:
            notes.append(f"{comp} {r['game_id']} {r['team']}: own {r['poss']} vs opp {r['opp_poss']} possessions")
    if comp == "feb" and (PROC / "feb" / "checks_possessions.csv").exists():
        ch = pd.read_csv(PROC / "feb" / "checks_possessions.csv", dtype={"game_id": str})
        ch = ch[ch["game_id"].isin(ids) & (ch["diff"] != 0)]
        for _, r in ch.iterrows():
            notes.append(f"feb {r['game_id']} {r['team']}: {r['stat']} pbp {r['pbp']} vs box {r['box']}")
    for gid in sorted(ids):
        p = pd.read_csv(PROC / comp / f"{gid}_pbp.csv", usecols=["text"])["text"].astype(str)
        fga = p.str.contains(r"TIRO DE [23] (?:ANOTADO|FALLADO)", regex=True).sum()
        n_shots = len(pd.read_csv(PROC / comp / f"{gid}_shots.csv"))
        if fga != n_shots:
            notes.append(f"{comp} {gid}: shot chart {n_shots} shots vs play-by-play {fga} FGA")
    return notes


def notify(title, msg):
    if sys.platform == "darwin":
        msg = msg.replace('"', "'")
        subprocess.run(["osascript", "-e", f'display notification "{msg}" with title "{title}"'],
                       capture_output=True)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="Daily data update (LF Endesa + EuroLeague Women).")
    ap.add_argument("--no-download", action="store_true", help="skip the scrapers, only re-process")
    args = ap.parse_args()

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    lock = open(LOG_DIR / ".lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit("Another update is already running.")

    rep = Report()
    before = {c: game_ids(c) for c in COMPS}
    raw_before = raw_ids()

    if not args.no_download:
        run(rep, "LF Endesa: calendar + download + CSV", ["src/scrapers/feb_calendar.py", "--all-played"])
        run(rep, "EuroLeague Women: download", ["src/scrapers/fiba_scraper.py"])
    run(rep, "EuroLeague Women: CSV", ["src/parse_fiba.py"])

    raw_after = raw_ids()
    new = {c: game_ids(c) - before[c] for c in COMPS}
    rep.lines.append("\n## New games")
    for i, c in enumerate(COMPS):
        rep.lines.append(f"- {COMPS[c]}: {len(new[c])} new ({len(raw_after[i] - raw_before[i])} new raw downloads), "
                         f"{len(game_ids(c))} games in total")
        if new[c]:
            g = pd.read_csv(PROC / c / "games.csv", dtype={"game_id": str}).set_index("game_id")
            for gid in sorted(new[c]):
                if gid in g.index:
                    r = g.loc[gid]
                    rep.lines.append(f"  - {gid}  {r['home']} {r['home_pts']}-{r['away_pts']} {r['away']}")
        # raw downloaded but not converted
        excluded = {f.name.split("_")[0] for f in (PROC / c / "excluded_qualifiers").glob("*_pbp.csv")}
        missing = {x for x in raw_after[i] if x not in game_ids(c) and x not in excluded
                   and not list((QUAR / c).glob(f"{x}_*"))}
        for gid in sorted(missing):
            rep.problems.append(f"{COMPS[c]} {gid}: downloaded but not converted to CSV")

    for c in COMPS:
        for gid, why in validate_scores(c, new[c]).items():
            quarantine(c, gid)
            new[c].discard(gid)
            rep.problems.append(f"{COMPS[c]} {gid} QUARANTINED ({why}) -> data/quarantine/{c}/")

    run(rep, "Possessions LF Endesa", ["src/possessions.py", "--comp", "feb"])
    run(rep, "Possessions EuroLeague Women", ["src/possessions.py", "--comp", "fiba"])
    run(rep, "Player box scores (+ FEB check)", ["src/player_stats.py", "--check"])

    notes = []
    for c in COMPS:
        try:
            notes += checks_new(c, new[c])
        except Exception as e:  # noqa: BLE001
            rep.problems.append(f"checks {c}: {e}")
    rep.lines.append("\n## Checks of the new games")
    rep.lines += [f"- {n}" for n in notes] or ["- all OK"]

    ck = ROOT / "assets" / "checklist.csv"
    known = set(pd.read_csv(ck)["file"]) if ck.exists() else set()
    run(rep, "Image checklist", ["src/assets_checklist.py"])
    if ck.exists():
        df = pd.read_csv(ck)
        df = df[df["kind"] != "competition"]
        miss = df[~df["found"].astype(bool)]
        fresh = miss[~miss["file"].isin(known)]  # teams / players that appeared in this run
        rep.lines.append(f"\n## Images: {len(df) - len(miss)} of {len(df)} found; "
                         f"new teams/players without photo in this run: {len(fresh)}")
        rep.lines += [f"- {r['kind']}: {r['team']} {'' if pd.isna(r['player']) else r['player']} ({r['competition']})"
                      for _, r in fresh.iterrows()]

    text = rep.text()
    stamp = f"{rep.started:%Y-%m-%d_%H%M}"
    (LOG_DIR / f"{stamp}.md").write_text(text)
    (LOG_DIR / "latest.md").write_text(text)
    (LOG_DIR / "history.jsonl").open("a").write(json.dumps({
        "run": stamp, "new_feb": sorted(new["feb"]), "new_fiba": sorted(new["fiba"]),
        "problems": rep.problems}) + "\n")
    print(text)

    n_new = len(new["feb"]) + len(new["fiba"])
    msg = f"{len(new['feb'])} LF Endesa + {len(new['fiba'])} EuroLeague new games"
    msg += f" | {len(rep.problems)} problem(s), see data/update_log/latest.md" if rep.problems else " | all OK"
    if n_new or rep.problems:
        notify("FMP data update", msg)
    sys.exit(1 if any(not ok for _, ok, _ in rep.steps) else 0)


if __name__ == "__main__":
    main()

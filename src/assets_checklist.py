"""Create the assets/ folders and list every image the app can use.

    python3 src/assets_checklist.py

Writes assets/checklist.csv (kind, competition, team, player, file to create, found yes/no) and
prints a summary. Drop an image with the listed name in the listed folder and the app picks it up.
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import media  # noqa: E402

DATA = media.ROOT / "data" / "processed"
COMPS = {"LF Endesa": "feb", "EuroLeague Women": "fiba"}


def main():
    rows = []
    for comp in COMPS:
        found = media._find(media.ASSETS / "competitions", [media.COMP_SLUG[comp]])
        rows.append(("competition", comp, "", "", f"competitions/{media.COMP_SLUG[comp]}.png", bool(found)))
    teams_done, players_done = set(), set()
    for comp, folder in COMPS.items():
        pl = pd.read_csv(DATA / folder / "players.csv", dtype=str)
        for team in sorted(pl["team"].unique()):
            ts = media.team_slug(team)
            (media.ASSETS / "players" / ts).mkdir(parents=True, exist_ok=True)
            if ts not in teams_done:
                teams_done.add(ts)
                rows.append(("team", comp, team, "", f"teams/{ts}.png",
                             bool(media._find(media.ASSETS / "teams", [ts]))))
        for _, p in pl.sort_values(["team", "player"]).iterrows():
            ts, key = media.team_slug(p["team"]), media.player_slugs(p["player"])[-1]
            if (ts, key) in players_done:
                continue
            players_done.add((ts, key))
            rows.append(("player", comp, p["team"], p["player"], f"players/{ts}/{key}.jpg",
                         media.has_player_photo(p["player"], p["team"], p["license"])))
    (media.ASSETS / "competitions").mkdir(parents=True, exist_ok=True)
    (media.ASSETS / "teams").mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows, columns=["kind", "competition", "team", "player", "file", "found"])
    df.to_csv(media.ASSETS / "checklist.csv", index=False)
    for kind, g in df.groupby("kind", sort=False):
        print(f"{kind:12s} {g['found'].sum():4d} of {len(g):4d} images found")
    print(f"Full list: {media.ASSETS / 'checklist.csv'}")


if __name__ == "__main__":
    main()

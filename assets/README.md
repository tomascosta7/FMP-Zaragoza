# Images (competition logos, team crests, player photos)

The image files stay on this computer only (see `.gitignore`); this README and `checklist.csv` go to GitHub.

| What | Folder | File name | Example |
|---|---|---|---|
| Competition logo | `assets/competitions/` | competition slug | `lf-endesa.png`, `euroleague-women.png` |
| Team crest | `assets/teams/` | team slug | `casademont-zaragoza.png` |
| Player photo | `assets/players/<team slug>/` | initial + first surname | `casademont-zaragoza/m-ortiz.jpg` |

## FEB player photos (automatic)

```bash
python3 src/scrapers/feb_player_photos.py --team 1008630   # Casademont Zaragoza (needs internet, run on the Mac)
python3 src/scrapers/feb_player_photos.py                  # every team in data/raw/feb
python3 src/assets_checklist.py                            # update checklist.csv
```

- Saves `assets/players/<team slug>/<FEB player id>.jpg` once (existing files are skipped; `--force` downloads again).
- The FEB player id is the person (`idPlayer`); the licence is per team (`idLicense`). The link between them comes from the
  play-by-play and is saved in `data/processed/feb/player_ids.csv` (IDs only, never names). A player who changes team keeps one photo.
- `assets/players/photos_manifest.csv`: source URL, date, size, SHA-1 and status of every photo
  (`ok`, `feb_placeholder` = FEB generic silhouette, not saved, `not_an_image`, `error`).
- `--team-page` also reads https://www.feb.es/competiciones/equipo/<id> to catch players with no game yet.
- A photo you add by hand (`m-ortiz.jpg`) wins over the FEB one. Neither app ever calls FEB: they only read these files.
- Source to cite: Federación Española de Baloncesto (feb.es).

- Formats: `.png`, `.jpg`, `.jpeg`, `.webp`, `.svg`. Big photos are shrunk automatically.
- A player photo can also be named after her full name (`m-ortiz-vives.jpg`) or her licence ID.
- One photo per player serves both competitions (LF Endesa and EuroLeague Women).
- Crests: transparent PNG looks best. Player photos: portrait crop, face in the upper half.
- Until an image exists, the app shows a placeholder (initials in the team colour, shirt number when known).
- After adding images, run `python3 src/assets_checklist.py` to update `checklist.csv` (what is found / missing).
- Cite the source of every image (club, FEB, FIBA) in the FMP and use only images you have permission for.

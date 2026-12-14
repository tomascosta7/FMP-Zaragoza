# Images (competition logos, team crests, player photos)

The image files stay on this computer only (see `.gitignore`); this README and `checklist.csv` go to GitHub.

| What | Folder | File name | Example |
|---|---|---|---|
| Competition logo | `assets/competitions/` | competition slug | `lf-endesa.png`, `euroleague-women.png` |
| Team crest | `assets/teams/` | team slug | `casademont-zaragoza.png` |
| Player photo | `assets/players/<team slug>/` | initial + first surname | `casademont-zaragoza/m-ortiz.jpg` |

- Formats: `.png`, `.jpg`, `.jpeg`, `.webp`, `.svg`. Big photos are shrunk automatically.
- A player photo can also be named after her full name (`m-ortiz-vives.jpg`) or her licence ID.
- One photo per player serves both competitions (LF Endesa and EuroLeague Women).
- Crests: transparent PNG looks best. Player photos: portrait crop, face in the upper half.
- Until an image exists, the app shows a placeholder (initials in the team colour, shirt number when known).
- After adding images, run `python3 src/assets_checklist.py` to update `checklist.csv` (what is found / missing).
- Cite the source of every image (club, FEB, FIBA) in the FMP and use only images you have permission for.

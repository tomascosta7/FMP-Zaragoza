"""Images for the app: competition logos, team crests and player photos.

Real images live in assets/ (kept out of GitHub, like the raw data):
    assets/competitions/<competition>.png        e.g. lf-endesa.png, euroleague-women.png
    assets/teams/<team>.png                      e.g. casademont-zaragoza.png
    assets/players/<team>/<player>.jpg           e.g. casademont-zaragoza/m-hempe.jpg
Any of .png .jpg .jpeg .webp .svg works. A player file can also be named after her full name
(m-ortiz-vives.jpg) or her licence ID (11300255.jpg). Photos downloaded by
src/scrapers/feb_player_photos.py are named <FEB player id>.jpg and found through the licence. Run `python3 src/assets_checklist.py`
for the full list of expected file names.

Anything missing gets a generated placeholder (initials in the team colour), so the app never
shows an empty slot and real images appear as soon as they are dropped in the folder.
"""
from __future__ import annotations

import base64
import hashlib
import io
import re
import unicodedata
from functools import lru_cache
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
EXTS = (".png", ".jpg", ".jpeg", ".webp", ".svg")

COMP_SLUG = {"LF Endesa": "lf-endesa", "EuroLeague Women": "euroleague-women"}
COMP_SHORT = {"LF Endesa": "LF", "EuroLeague Women": "EW"}
COMP_COLOR = {"LF Endesa": "#C8102E", "EuroLeague Women": "#1F2A44"}
# same club, different spelling in FEB and FIBA data -> one crest / one photo folder
TEAM_ALIASES = {"VALENCIA B.C.": "valencia-basket", "VALENCIA BASKET CLUB": "valencia-basket"}
TEAM_COLORS = {"casademont-zaragoza": "#9B1B30", "fenerbahce-spor-kulubu": "#0B1F4B"}
PALETTE = ["#1D4ED8", "#047857", "#7C3AED", "#B45309", "#0F766E", "#BE185D", "#4338CA",
           "#15803D", "#9A3412", "#0369A1", "#6D28D9", "#A16207", "#334155", "#B91C1C"]
_GENERIC = {"BASKET", "BASKETBALL", "CLUB", "B.C.", "BC", "SPOR", "KULÜBÜ", "KULUBU", "A.C.", "AC", "CS",
            "KS", "KP", "KKZ", "AZS", "DVTK", "ZVVZ", "USK", "CB", "SK", "THE", "DE", "LA"}


# ---------------------------------------------------------------- names
def slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def team_slug(team: str) -> str:
    return TEAM_ALIASES.get(str(team).upper().strip()) or slug(team)


def player_slugs(name: str) -> list[str]:
    """'M. ORTIZ VIVES' -> ['m-ortiz-vives', 'm-ortiz'] (the short form matches FEB and FIBA spellings)."""
    full = slug(name)
    first, _, rest = str(name).partition(". ")
    short = slug(f"{first} {rest.split()[0]}") if rest.split() else full
    return [full] if short == full else [full, short]


def team_color(team: str) -> str:
    """Club colour: set by hand in TEAM_COLORS, else the main colour of the club crest, else a palette colour."""
    s = team_slug(team)
    if s in TEAM_COLORS:
        return TEAM_COLORS[s]
    crest = _find(ASSETS / "teams", [s])
    c = _crest_color(str(crest), crest.stat().st_mtime) if crest else None
    return c or PALETTE[int(hashlib.md5(s.encode()).hexdigest(), 16) % len(PALETTE)]


@lru_cache(maxsize=256)
def _crest_color(path: str, _mtime: float) -> str | None:
    """Most frequent saturated colour of a crest image, darkened if needed so white text stays readable on it."""
    try:
        from PIL import Image
        im = Image.open(path).convert("RGBA")
        im.thumbnail((96, 96))
        counts: dict = {}
        for r, g, b, a in im.getdata():
            if a < 200:
                continue
            mx, mn = max(r, g, b), min(r, g, b)
            if mx - mn < 60 or mx < 50 or mn > 225:      # greys, black, white
                continue
            k = (r // 24, g // 24, b // 24)
            counts[k] = counts.get(k, 0) + 1
        if not counts:
            return None
        lum_of = lambda c: (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) / 255  # noqa: E731
        top = sorted(counts, key=counts.get, reverse=True)[:3]
        cols = [tuple(v * 24 + 12 for v in k) for k in top]
        # prefer a colour that is already dark enough (e.g. navy over yellow), if it is a real part of the crest
        dark = [c for c, k in zip(cols, top) if lum_of(c) <= 0.45 and counts[k] >= 0.25 * counts[top[0]]]
        r, g, b = dark[0] if dark else cols[0]
        lum = lum_of((r, g, b))
        if lum > 0.45:                                   # too light for white text: darken
            f = 0.45 / lum
            r, g, b = (int(v * f) for v in (r, g, b))
        return f"#{r:02X}{g:02X}{b:02X}"
    except Exception:  # noqa: BLE001
        return None


def team_initials(team: str) -> str:
    words = [w for w in re.split(r"[\s\-]+", str(team).upper()) if w.isalpha() and w not in _GENERIC and len(w) > 2]
    words = words or str(team).split()
    return "".join(w[0] for w in words[:3])


def player_initials(name: str) -> str:
    first, _, rest = str(name).partition(". ")
    return (first[:1] + (rest[:1] if rest else "")).upper()


def short_name(name: str) -> str:
    """'M. ORTIZ VIVES' -> 'M. Ortiz Vives'."""
    first, _, rest = str(name).partition(". ")
    return f"{first}. {rest.title()}" if rest else str(name).title()


# ---------------------------------------------------------------- files
def _find(folder: Path, stems: list[str]) -> Path | None:
    for stem in stems:
        for ext in EXTS:
            p = folder / f"{stem}{ext}"
            if p.exists():
                return p
    return None


@lru_cache(maxsize=1024)
def _file_uri(path: str, mtime: float, max_px: int) -> str:
    p = Path(path)
    if p.suffix.lower() == ".svg":
        return "data:image/svg+xml;base64," + base64.b64encode(p.read_bytes()).decode()
    try:  # shrink big photos so the page stays light
        from PIL import Image
        im = Image.open(p)
        im.thumbnail((max_px, max_px))
        buf = io.BytesIO()
        if im.mode in ("RGBA", "LA", "P"):
            im.save(buf, "PNG")
            mime = "png"
        else:
            im.convert("RGB").save(buf, "JPEG", quality=88)
            mime = "jpeg"
        return f"data:image/{mime};base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        mime = "jpeg" if p.suffix.lower() in (".jpg", ".jpeg") else p.suffix.lower().lstrip(".")
        return f"data:image/{mime};base64," + base64.b64encode(p.read_bytes()).decode()


def _uri(p: Path, max_px: int = 320) -> str:
    return _file_uri(str(p), p.stat().st_mtime, max_px)


def _svg(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


# ---------------------------------------------------------------- placeholders
def _team_placeholder(team: str) -> str:
    c, ini = team_color(team), escape(team_initials(team))
    fs = 34 if len(ini) <= 2 else 26
    return _svg(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 112">'
                f'<path d="M50 3 L94 17 V55 C94 82 74 101 50 109 C26 101 6 82 6 55 V17 Z" fill="{c}"/>'
                f'<path d="M50 11 L86 23 V55 C86 77 70 93 50 100 C30 93 14 77 14 55 V23 Z" fill="none" '
                f'stroke="white" stroke-opacity=".45" stroke-width="2"/>'
                f'<text x="50" y="64" text-anchor="middle" font-family="Helvetica,Arial,sans-serif" '
                f'font-weight="700" font-size="{fs}" fill="white">{ini}</text></svg>')


def _comp_placeholder(comp: str) -> str:
    c, t = COMP_COLOR.get(comp, "#334155"), escape(COMP_SHORT.get(comp, comp[:2].upper()))
    return _svg(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                f'<rect x="4" y="4" width="92" height="92" rx="22" fill="{c}"/>'
                f'<circle cx="50" cy="50" r="30" fill="none" stroke="white" stroke-opacity=".35" stroke-width="3"/>'
                f'<path d="M20 50 H80 M50 20 V80" stroke="white" stroke-opacity=".35" stroke-width="3"/>'
                f'<text x="50" y="61" text-anchor="middle" font-family="Helvetica,Arial,sans-serif" '
                f'font-weight="800" font-size="30" fill="white">{t}</text></svg>')


def _player_placeholder(name: str, team: str, number=None) -> str:
    c, ini = team_color(team), escape(player_initials(name))
    num = "" if number in (None, "") else escape(str(number))
    badge = (f'<circle cx="75" cy="75" r="15" fill="white"/><circle cx="75" cy="75" r="12.5" fill="{c}"/>'
             f'<text x="75" y="80" text-anchor="middle" font-family="Helvetica,Arial,sans-serif" '
             f'font-weight="700" font-size="{13 if len(num) < 3 else 10}" fill="white">{num}</text>') if num else ""
    return _svg(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                f'<circle cx="50" cy="50" r="48" fill="{c}" fill-opacity=".14"/>'
                f'<circle cx="50" cy="50" r="48" fill="none" stroke="{c}" stroke-width="3"/>'
                f'<text x="50" y="61" text-anchor="middle" font-family="Helvetica,Arial,sans-serif" '
                f'font-weight="700" font-size="32" fill="{c}">{ini}</text>{badge}</svg>')


# ---------------------------------------------------------------- public API
def competition_logo(comp: str) -> str:
    p = _find(ASSETS / "competitions", [COMP_SLUG.get(comp, slug(comp))])
    return _uri(p, 240) if p else _comp_placeholder(comp)


def team_crest(team: str) -> str:
    p = _find(ASSETS / "teams", [team_slug(team)])
    return _uri(p, 240) if p else _team_placeholder(team)


FEB_IDS = ROOT / "data" / "processed" / "feb" / "player_ids.csv"


@lru_cache(maxsize=4)
def _feb_ids(mtime: float) -> dict[str, str]:
    import csv
    with FEB_IDS.open() as fh:
        return {r["license"]: r["player_id"] for r in csv.DictReader(fh) if r.get("conflict") != "True"}


def feb_player_id(license) -> str | None:
    """FEB licence -> FEB player id (the person; also the id of the FEB photo). Built by
    src/scrapers/feb_player_photos.py from the play-by-play (idLicense / idPlayer), IDs only."""
    if license in (None, "") or not FEB_IDS.exists():
        return None
    pid = _feb_ids(FEB_IDS.stat().st_mtime).get(str(license))
    if pid:
        return pid
    import crosscomp  # EuroLeague Women player who also plays in LF Endesa
    return crosscomp.feb_player_id_for_fiba(license)


def feb_photo_file(player_id) -> Path | None:
    """Photo downloaded by feb_player_photos.py: assets/players/<any team>/<FEB player id>.jpg
    (any team folder, so a player who changed team mid-season keeps one photo)."""
    if player_id in (None, ""):
        return None
    for ext in EXTS:
        hits = sorted((ASSETS / "players").glob(f"*/{player_id}{ext}"))
        if hits:
            return hits[0]
    return None


def _player_file(name: str, team: str, license=None) -> Path | None:
    stems = player_slugs(name) + ([str(license)] if license not in (None, "") else [])
    p = _find(ASSETS / "players" / team_slug(team), stems)  # a photo you added by hand wins
    return p or feb_photo_file(feb_player_id(license)) or feb_photo_file(license)


def player_photo(name: str, team: str, license=None, number=None) -> str:
    p = _player_file(name, team, license)
    return _uri(p, 360) if p else _player_placeholder(name, team, number)


def has_player_photo(name: str, team: str, license=None) -> bool:
    return _player_file(name, team, license) is not None


# ---------------------------------------------------------------- HTML pieces
CSS = """
<style>
.mx-head{display:flex;align-items:center;gap:18px;margin:-8px 0 6px}
.mx-head .crest{width:72px;height:80px;object-fit:contain}
.mx-head h1{margin:0;padding:0;font-size:2.3rem;line-height:1.1}
.mx-head .sub{display:flex;align-items:center;gap:8px;color:#6B7280;font-size:.95rem;margin-top:4px}
.mx-head .sub img{width:22px;height:22px;object-fit:contain}
.mx-side{display:flex;align-items:center;gap:10px;margin:4px 0 8px}
.mx-side img{width:40px;height:44px;object-fit:contain}
.mx-side b{font-size:.95rem}
.mx-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(168px,1fr));gap:14px}
.mx-card{border:1px solid #E5E7EB;border-radius:14px;padding:14px 12px 12px;text-align:center;background:#fff}
.mx-card .ph{width:96px;height:96px;border-radius:50%;object-fit:cover;object-position:top center;
  background:#F3F4F6;border:3px solid var(--tc)}
.mx-card .nm{font-weight:700;margin-top:8px;font-size:.98rem;line-height:1.2}
.mx-card .no{color:var(--tc);font-weight:700;font-size:.85rem}
.mx-card .st{display:flex;justify-content:space-around;margin-top:8px;font-size:.78rem;color:#6B7280}
.mx-card .st b{display:block;color:#111827;font-size:.95rem}
.mx-strip{display:flex;flex-wrap:wrap;gap:10px;margin:2px 0 10px}
.mx-chip{display:flex;align-items:center;gap:8px;border:1px solid #E5E7EB;border-radius:999px;padding:4px 12px 4px 4px;
  font-size:.88rem;background:#fff}
.mx-chip img{width:34px;height:34px;border-radius:50%;object-fit:cover;object-position:top center}
.mx-unit{display:flex;align-items:center;gap:14px;border:1px solid #E5E7EB;border-radius:14px;padding:10px 14px;
  margin-bottom:10px;background:#fff}
.mx-unit .faces{display:flex}
.mx-unit .faces img{width:46px;height:46px;border-radius:50%;object-fit:cover;object-position:top center;
  border:2px solid #fff;margin-left:-10px;background:#F3F4F6}
.mx-unit .faces img:first-child{margin-left:0}
.mx-unit .txt{flex:1;font-size:.9rem}
.mx-unit .net{font-weight:800;font-size:1.2rem}
.mx-games{display:flex;gap:10px;overflow-x:auto;padding-bottom:6px;margin-bottom:8px}
.mx-game{min-width:118px;border:1px solid #E5E7EB;border-radius:12px;padding:8px;text-align:center;font-size:.8rem;
  background:#fff;border-top:4px solid var(--rc)}
.mx-game img{width:40px;height:44px;object-fit:contain;margin:4px 0}
.mx-game .sc{font-weight:700;font-size:.9rem}
</style>
"""


def img(uri: str, cls: str = "", title: str = "") -> str:
    return f'<img src="{uri}" class="{cls}" title="{escape(title)}" alt="{escape(title)}"/>'

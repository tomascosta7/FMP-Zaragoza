"""Player bio for the apps: one row per FEB player id, manual data first, FEB page second.

    from player_bio import bio_by_player_id, bio_by_license, bio_line
    bio_by_license("11300255")  -> {'position': 'PG', 'height_cm': 183, 'age': 34, 'nationality': 'Spain', ...}

Sources (joined on the FEB player id, never on names):
  1. data/manual/player_bio.csv            filled by hand (wins when it has a value)
  2. data/processed/feb/player_bio_feb.csv from src/scrapers/feb_player_bio.py
A missing value stays None (shown as "–"), never zero. `source` says where each row came from.
"""
from __future__ import annotations

import csv
import unicodedata
from datetime import date
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANUAL = ROOT / "data" / "manual" / "player_bio.csv"
FEB = ROOT / "data" / "processed" / "feb" / "player_bio_feb.csv"
FEB_IDS = ROOT / "data" / "processed" / "feb" / "player_ids.csv"

POSITIONS = {"PG": "Point guard", "SG": "Shooting guard", "SF": "Small forward", "PF": "Power forward", "C": "Center"}
_FEB_POS = {"base": "PG", "escolta": "SG", "alero": "SF", "ala-pivot": "PF", "ala pivot": "PF", "pivot": "C",
            "point guard": "PG", "shooting guard": "SG", "small forward": "SF", "power forward": "PF",
            "center": "C", "centre": "C", "g": "PG", "f": "SF"}
_NATION = {  # FEB (Spanish) -> English, as in the manual file
    "espana": "Spain", "estados unidos": "United States", "eeuu": "United States", "usa": "United States",
    "francia": "France", "alemania": "Germany", "italia": "Italy", "portugal": "Portugal",
    "reino unido": "United Kingdom", "gran bretana": "United Kingdom", "inglaterra": "England",
    "irlanda": "Ireland", "belgica": "Belgium", "paises bajos": "Netherlands", "holanda": "Netherlands",
    "suecia": "Sweden", "noruega": "Norway", "finlandia": "Finland", "dinamarca": "Denmark",
    "polonia": "Poland", "republica checa": "Czech Republic", "chequia": "Czech Republic",
    "eslovaquia": "Slovakia", "hungria": "Hungary", "rumania": "Romania", "bulgaria": "Bulgaria",
    "serbia": "Serbia", "croacia": "Croatia", "eslovenia": "Slovenia", "bosnia y herzegovina": "Bosnia and Herzegovina",
    "montenegro": "Montenegro", "macedonia del norte": "North Macedonia", "macedonia": "North Macedonia",
    "grecia": "Greece", "turquia": "Turkey", "rusia": "Russia", "ucrania": "Ukraine", "bielorrusia": "Belarus",
    "letonia": "Latvia", "lituania": "Lithuania", "estonia": "Estonia", "israel": "Israel", "suiza": "Switzerland",
    "austria": "Austria", "canada": "Canada", "mexico": "Mexico", "brasil": "Brazil", "argentina": "Argentina",
    "uruguay": "Uruguay", "chile": "Chile", "colombia": "Colombia", "venezuela": "Venezuela",
    "republica dominicana": "Dominican Republic", "puerto rico": "Puerto Rico", "cuba": "Cuba",
    "nigeria": "Nigeria", "senegal": "Senegal", "mali": "Mali", "camerun": "Cameroon", "costa de marfil": "Ivory Coast",
    "guinea ecuatorial": "Equatorial Guinea", "cabo verde": "Cape Verde", "angola": "Angola",
    "republica democratica del congo": "DR Congo", "congo": "Congo", "marruecos": "Morocco", "egipto": "Egypt",
    "australia": "Australia", "nueva zelanda": "New Zealand", "japon": "Japan", "china": "China", "corea del sur": "South Korea",
}


def _key(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower().strip()
    return " ".join(s.replace("_", " ").split())


def norm_position(v) -> str | None:
    k = _key(v)
    if not k:
        return None
    if k.upper() in POSITIONS:
        return k.upper()
    return _FEB_POS.get(k) or _FEB_POS.get(k.replace("-", " ")) or str(v).strip().title()


def norm_nationality(v) -> str | None:
    k = _key(v)
    return (_NATION.get(k) or str(v).strip().title()) if k else None


def _num(v) -> int | None:
    try:
        n = int(float(str(v).strip()))
        return n if n > 0 else None  # 0 / negative = unknown, never a real value
    except (TypeError, ValueError):
        return None


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _age(birth_date: str | None, birth_year: int | None, today: date | None = None) -> int | None:
    today = today or date.today()
    if birth_date:
        try:
            b = date.fromisoformat(birth_date)
            return today.year - b.year - ((today.month, today.day) < (b.month, b.day))
        except ValueError:
            pass
    return today.year - birth_year if birth_year else None  # birth year only: age reached this year


def _mt(p: Path) -> float:
    return p.stat().st_mtime if p.exists() else 0.0


@lru_cache(maxsize=4)
def _load(_m1: float, _m2: float) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in _rows(FEB):  # 2. FEB page
        pid = str(r.get("player_id", "")).strip()
        if not pid or r.get("status") != "ok":
            continue
        out[pid] = {"player_id": pid, "full_name": (r.get("full_name") or "").title() or None,
                    "position": norm_position(r.get("position_feb")), "height_cm": _num(r.get("height_cm")),
                    "weight_kg": _num(r.get("weight_kg")), "birth_date": r.get("birth_date") or None,
                    "birth_year": _num((r.get("birth_date") or "")[:4]), "birth_place": r.get("birth_place") or None,
                    "nationality": norm_nationality(r.get("nationality_feb")), "source": "feb"}
    for r in _rows(MANUAL):  # 1. manual file wins, field by field
        pid = str(r.get("player_id", "")).strip()
        if not pid:
            continue
        man = {"full_name": (r.get("full_name") or "").title() or None, "position": norm_position(r.get("position")),
               "height_cm": _num(r.get("height_cm")), "weight_kg": _num(r.get("weight_kg")),
               "birth_year": _num(r.get("birth_year")), "nationality": norm_nationality(r.get("nationality"))}
        row = out.setdefault(pid, {"player_id": pid, "birth_date": None, "birth_place": None, "source": "manual"})
        used = False
        for k, v in man.items():
            if v is not None:
                if row.get(k) is not None and row[k] != v and k != "full_name":
                    row.setdefault("differs", []).append(k)  # manual and FEB disagree: kept manual
                row[k] = v
                used = True
            else:
                row.setdefault(k, None)
        if used and row["source"] == "feb":
            row["source"] = "manual+feb"
        if row.get("birth_date") and row.get("birth_year") and row["birth_date"][:4] != str(row["birth_year"]):
            row["birth_date"] = None  # manual birth year contradicts the FEB date: trust manual, drop the date
    for row in out.values():
        row["age"] = _age(row.get("birth_date"), row.get("birth_year"))
        row["position_name"] = POSITIONS.get(row.get("position") or "", row.get("position"))
    return out


def all_bios() -> dict[str, dict]:
    return _load(_mt(MANUAL), _mt(FEB))


def bio_by_player_id(player_id) -> dict | None:
    return all_bios().get(str(player_id).strip()) if player_id not in (None, "") else None


@lru_cache(maxsize=4)
def _lic(_m: float) -> dict[str, str]:
    return {r["license"]: r["player_id"] for r in _rows(FEB_IDS) if r.get("conflict") != "True"}


def bio_by_license(license) -> dict | None:
    """App (Streamlit) players are keyed by FEB licence; the bio is keyed by FEB player id."""
    if license in (None, ""):
        return None
    pid = _lic(_mt(FEB_IDS)).get(str(license).strip())
    if not pid:
        import crosscomp  # EuroLeague Women player who also plays in LF Endesa
        pid = crosscomp.feb_player_id_for_fiba(str(license).strip())
    return bio_by_player_id(pid) if pid else None


def bio_line(b: dict | None, sep: str = " · ") -> str:
    """Short text for cards: 'PG · 183 cm · 34 y'. Empty string when nothing is known."""
    if not b:
        return ""
    parts = [b.get("position"), f"{b['height_cm']} cm" if b.get("height_cm") else None,
             f"{b['age']} y" if b.get("age") else None]
    return sep.join(p for p in parts if p)


if __name__ == "__main__":  # quick check: python3 src/player_bio.py
    rows = all_bios()
    print(f"{len(rows)} players with bio  (manual: {MANUAL.exists()}, FEB: {FEB.exists()})")
    for r in list(rows.values())[:30]:
        print(f"  {r['player_id']:>8s} {str(r.get('full_name') or '')[:30]:30s} {bio_line(r):22s} "
              f"{r.get('nationality') or '–':16s} [{r['source']}]" + (f"  differs: {r['differs']}" if r.get("differs") else ""))

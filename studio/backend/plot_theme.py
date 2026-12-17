"""Look and feel of the app: club colours, Plotly template and the HTML components
(banner, KPI cards, next-match card, standings table, section titles, report bars).

Club palette and the Plotly template "zgz" used by the analysis API (studio/backend/analysis.py).
"""
from __future__ import annotations

from html import escape

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio

import media

# ---------------------------------------------------------------- palette (Casademont Zaragoza)
MAROON, MAROON_2, RED, RED_SOFT = "#5A0F1F", "#7A1A30", "#C8102E", "#F7E3E6"
INK, MUTED, LINE, BG = "#22181C", "#7A6E72", "#E8E1DD", "#F6F3F1"
LEAGUE = "#BCAEB3"          # league / comparison series (warm grey)
GOOD, MID, BAD = "#1E7A4F", "#D9962B", "#C2410C"
HEAD_FONT = "Archivo, Inter, sans-serif"

# ---------------------------------------------------------------- Plotly template
pio.templates["zgz"] = go.layout.Template(layout=dict(
    font=dict(family="Archivo, Inter, sans-serif", size=13, color=INK),
    title=dict(font=dict(family=HEAD_FONT, size=17, color=INK, weight=800), x=0.01, xanchor="left"),
    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    colorway=[RED, LEAGUE, MAROON, "#E58A97", "#B8A9AE"],
    xaxis=dict(automargin=True, gridcolor="#F2ECEA", zerolinecolor="#D6CCC8", linecolor="rgba(0,0,0,0)", showline=False, tickfont=dict(color=MUTED),
               title=dict(font=dict(color=MUTED, size=12))),
    yaxis=dict(automargin=True, gridcolor="#F2ECEA", zerolinecolor="#D6CCC8", linecolor="rgba(0,0,0,0)", showline=False, tickfont=dict(color=MUTED),
               title=dict(font=dict(color=MUTED, size=12))),
    legend=dict(font=dict(size=12, color=INK), bgcolor="rgba(0,0,0,0)"),
    hoverlabel=dict(bgcolor="white", bordercolor=LINE, font=dict(family="Archivo, Inter, sans-serif", size=12, color=INK)),
    bargap=0.3, barcornerradius=7,
    legend_orientation="h", legend_y=1.08, legend_x=0,
))
pio.templates.default = "zgz"


def tier_color(pct: float) -> str:
    """Percentile (100 = best) -> green / amber / orange."""
    return GOOD if pct >= 66.7 else (MID if pct >= 33.3 else BAD)


def rank_badge(rank: int, n: int) -> str:
    cls = "top" if rank <= max(3, round(n * .2)) else ("low" if rank > n - max(3, round(n * .2)) else "mid")
    return f'<span class="zb-rank {cls}">#{rank}<small>/{n}</small></span>'


def form_dots(results) -> str:
    return "".join(f'<span class="zb-dot {"w" if w else "l"}" title="{"Win" if w else "Loss"}">'
                   f'{"W" if w else "L"}</span>' for w in results)


def darker(hex_color: str, f: float = .55) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"#{int(r * f):02x}{int(g * f):02x}{int(b * f):02x}"


# ---------------------------------------------------------------- components
def section(title: str, sub: str = "") -> str:
    s = f'<div class="zb-sec-sub">{escape(sub)}</div>' if sub else ""
    return f'<div class="zb-sec"><div class="zb-sec-t">{escape(title)}</div>{s}</div>'


def banner(team: str, comp: str, chips: list[tuple[str, str]], form: list[bool], home: bool) -> str:
    c1 = MAROON if home else darker(media.team_color(team), .45)
    c2 = RED if home else media.team_color(team)
    chip_html = "".join(f'<div class="zb-chip"><span>{escape(k)}</span><b>{v}</b></div>' for k, v in chips)
    kicker = "Women · Match analysis" if home else "Competitor · Scouting"
    return f'''<div class="zb-banner" style="--c1:{c1};--c2:{c2}">
<div class="zb-banner-crest">{media.img(media.team_crest(team), "", team.title())}</div>
<div class="zb-banner-main"><div class="zb-kicker">{kicker}</div>
<div class="zb-title">{escape(team.title())}</div>
<div class="zb-comp">{media.img(media.competition_logo(comp), "", comp)}{escape(comp)} · 2026-27</div></div>
<div class="zb-banner-side"><div class="zb-chips">{chip_html}</div>
<div class="zb-form"><span>Form</span>{form_dots(form)}</div></div></div>'''


def sparkline(values, color: str = RED, w: int = 120, h: int = 34) -> str:
    v = [float(x) for x in values if pd.notna(x)]
    if len(v) < 2:
        return ""
    lo, hi = min(v), max(v)
    span = (hi - lo) or 1
    pts = [(i * (w - 4) / (len(v) - 1) + 2, h - 3 - (x - lo) / span * (h - 6)) for i, x in enumerate(v)]
    path = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"2,{h} " + path + f" {pts[-1][0]:.1f},{h}"
    return (f'<svg viewBox="0 0 {w} {h}" class="zb-spark"><polygon points="{area}" fill="{color}" fill-opacity=".08"/>'
            f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round"/>'
            f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3" fill="{color}"/></svg>')


def kpi_cards(items: list[dict]) -> str:
    """items: label, value, rank, n, sub (optional), spark (optional list)."""
    out = []
    for it in items:
        badge = rank_badge(it["rank"], it["n"]) if it.get("rank") else ""
        sub = f'<div class="zb-kpi-sub">{it["sub"]}</div>' if it.get("sub") else ""
        out.append(f'<div class="zb-kpi"><div class="zb-kpi-top"><span>{escape(it["label"])}</span>{badge}</div>'
                   f'<div class="zb-kpi-val">{it["value"]}</div>{sub}{sparkline(it.get("spark", []))}</div>')
    return f'<div class="zb-kpis">{"".join(out)}</div>'


def next_match(team: str, opp: str, home: bool, when: str, days: int | None, rnd: str, comp: str,
               rows: list[tuple[str, str, str, bool]]) -> str:
    """rows: (label, team value, opp value, team better?)."""
    home_t, away_t = (team, opp) if home else (opp, team)
    cnt = "" if days is None else (f"in {days} days" if days > 1 else ("tomorrow" if days == 1 else "today"))
    comp_rows = "".join(
        f'<div class="zb-cmp"><b class="{"win" if better else ""}">{a}</b><span>{escape(lab)}</span>'
        f'<b class="{"" if better else "win"}">{b}</b></div>' for lab, a, b, better in rows)
    return f'''<div class="zb-match"><div class="zb-match-head"><span>{escape(comp)} · Round {escape(str(rnd))}</span>
<span class="zb-count">{cnt}</span></div>
<div class="zb-match-teams"><div class="t">{media.img(media.team_crest(home_t), "", home_t.title())}
<b>{escape(home_t.title())}</b><small>Home</small></div>
<div class="vs">VS<small>{escape(when)}</small></div>
<div class="t">{media.img(media.team_crest(away_t), "", away_t.title())}<b>{escape(away_t.title())}</b>
<small>Away</small></div></div>
<div class="zb-cmp-head"><span>{escape(team.title().split()[-1])}</span><span>Season comparison</span><span>{escape(opp.title().split()[-1])}</span></div>
{comp_rows}</div>'''


def upcoming_row(opp: str, home: bool, when: str, rnd: str, info: str) -> str:
    return (f'<div class="zb-up">{media.img(media.team_crest(opp), "", opp.title())}<div>'
            f'<b>{"vs" if home else "@"} {escape(opp.title())}</b><span>R{escape(str(rnd))} · {escape(when)}'
            f'</span><span>{info}</span></div></div>')


def standings_table(table: pd.DataFrame, highlight: str) -> str:
    rows = []
    for _, r in table.iterrows():
        me = r["Team"].upper().split() == highlight.upper().split()
        net_c = GOOD if r["Net"] >= 0 else BAD
        rows.append(
            f'<tr class="{"me" if me else ""}"><td class="pos">{r["Pos"]}</td>'
            f'<td class="tm"><img src="{r["Crest"]}"/>{escape(r["Team"])}</td><td>{int(r["W"])}</td>'
            f'<td>{int(r["L"])}</td><td>{r["Win%"]:.0f}%</td><td>{r["+/-"]:+.1f}</td>'
            f'<td style="color:{net_c};font-weight:600">{r["Net"]:+.1f}</td>'
            f'<td class="fm">{form_dots([c == "W" for c in str(r["Last 5"])])}</td></tr>')
    return ('<div class="zb-table-wrap"><table class="zb-table"><thead><tr><th>#</th><th class="tm">Team</th>'
            '<th>W</th><th>L</th><th>Win%</th><th title="Point differential per game">+/-</th><th>Net</th>'
            f'<th>Last 5</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def pct_bars(rows: list[tuple[str, str, float, str]]) -> str:
    """rows: (label, value text, percentile, rank text) -> horizontal percentile bars."""
    out = []
    for lab, val, pct, rk in rows:
        out.append(f'<div class="zb-pb"><div class="zb-pb-top"><span>{escape(lab)}</span><b>{escape(val)}'
                   f'<small> {escape(rk)}</small></b></div><div class="zb-pb-bar"><i style="width:{max(pct, 3):.0f}%;'
                   f'background:{tier_color(pct)}"></i></div></div>')
    return "".join(out)


# ---------------------------------------------------------------- player page
def player_banner(photo: str, name: str, number, team: str, comp: str, chips: list[tuple[str, str]],
                  home: bool, back_url: str, bio: list[tuple[str, str]] | None = None, full_name: str = "") -> str:
    c1 = MAROON if home else darker(media.team_color(team), .45)
    c2 = RED if home else media.team_color(team)
    chip_html = "".join(f'<div class="zb-chip"><span>{escape(k)}</span><b>{v}</b></div>' for k, v in chips)
    num = f'<span class="zb-pnum">#{escape(str(number))}</span>' if isinstance(number, str) and number else ""
    bio_html = ('<div class="zb-bio">' + "".join(f'<span><small>{escape(k)}</small>{escape(v)}</span>' for k, v in bio)
                + '</div>') if bio else ""
    full_html = f'<div class="zb-fullname">{escape(full_name)}</div>' if full_name else ""
    return f'''<a class="zb-back" href="{back_url}" target="_self">← Back to {escape(team.title())}</a>
<div class="zb-banner zb-pbanner" style="--c1:{c1};--c2:{c2}">
<div class="zb-pphoto"><img src="{photo}"/></div>
<div class="zb-banner-main"><div class="zb-kicker zb-pteam">{media.img(media.team_crest(team))}{escape(team.title())}</div>
<div class="zb-title">{escape(name)} {num}</div>{full_html}
<div class="zb-comp">{media.img(media.competition_logo(comp), "", comp)}{escape(comp)} · 2026-27</div>{bio_html}</div>
<div class="zb-banner-side"><div class="zb-chips">{chip_html}</div></div></div>'''


def stat_table(groups: list[tuple[str, list[tuple[str, str, str, float | None]]]]) -> str:
    """groups: (title, rows) with rows = (label, per game, per 40 / rate, percentile or None)."""
    body = ""
    for title, rows in groups:
        body += f'<tr class="grp"><td colspan="4">{escape(title)}</td></tr>'
        for lab, a, b, pct in rows:
            bar = "" if pct is None or pd.isna(pct) else (
                f'<div class="zb-pcw"><div class="zb-pb-bar"><i style="width:{max(pct, 3):.0f}%;'
                f'background:{tier_color(pct)}"></i></div><small>{pct:.0f}</small></div>')
            body += f'<tr><td>{escape(lab)}</td><td>{a}</td><td>{b}</td><td class="pc">{bar}</td></tr>'
    return ('<div class="zb-table-wrap"><table class="zb-table zb-stats"><thead><tr><th class="tm">Stat</th>'
            '<th>Per game</th><th>Per 40 / rate</th><th class="pc">League percentile</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def onoff_cards(on: dict, off: dict) -> str:
    def card(title, d, cls=""):
        return (f'<div class="zb-oo {cls}"><span>{title}</span><div class="zb-oo-row">'
                f'<div><b>{d["ORtg"]:.1f}</b><small>ORtg</small></div><div><b>{d["DRtg"]:.1f}</b><small>DRtg</small></div>'
                f'<div><b style="color:{GOOD if d["Net"] >= 0 else BAD}">{d["Net"]:+.1f}</b><small>Net</small></div></div>'
                f'<em>{int(d["poss"])} possessions</em></div>')
    diff = {k: on[k] - off[k] for k in ("ORtg", "DRtg", "Net")}
    diff_html = (f'<div class="zb-oo diff"><span>Impact (on − off)</span><div class="zb-oo-row">'
                 f'<div><b style="color:{GOOD if diff["ORtg"] >= 0 else BAD}">{diff["ORtg"]:+.1f}</b><small>ORtg</small></div>'
                 f'<div><b style="color:{GOOD if diff["DRtg"] <= 0 else BAD}">{diff["DRtg"]:+.1f}</b><small>DRtg</small></div>'
                 f'<div><b style="color:{GOOD if diff["Net"] >= 0 else BAD}">{diff["Net"]:+.1f}</b><small>Net</small></div>'
                 f'</div><em>per 100 possessions</em></div>')
    return f'<div class="zb-oos">{card("On court", on, "on")}{card("Off court", off)}{diff_html}</div>'


# ---------------------------------------------------------------- CSS
CSS = f"""
<style>
/* ---------- base ---------- */
.block-container{{padding-top:3.6rem;max-width:1380px}}
h1,h2,h3,h4{{font-family:{HEAD_FONT};letter-spacing:.2px}}
[data-testid="stHeader"]{{background:transparent}}
[data-testid="stSidebar"] [data-testid="stSidebarNav"] a span{{font-weight:600}}
[data-testid="stSidebar"] hr{{border-color:#6E2C4B}}
[data-testid="stCaptionContainer"]{{color:{MUTED}}}
/* ---------- section titles ---------- */
.zb-sec{{display:flex;align-items:baseline;gap:12px;margin:18px 0 10px}}
.zb-sec-t{{font-family:{HEAD_FONT};font-weight:800;font-size:1.45rem;text-transform:uppercase;letter-spacing:.6px;
  color:{MAROON};position:relative;padding-left:14px}}
.zb-sec-t:before{{content:"";position:absolute;left:0;top:4px;bottom:4px;width:5px;border-radius:3px;background:{RED}}}
.zb-sec-sub{{color:{MUTED};font-size:.85rem}}
/* ---------- banner ---------- */
.zb-banner{{display:flex;align-items:center;gap:26px;padding:22px 30px;border-radius:20px;color:#fff;
  background:radial-gradient(circle at 85% -20%,rgba(255,255,255,.16),transparent 45%),
  linear-gradient(115deg,var(--c1) 0%,var(--c1) 55%,var(--c2) 140%);box-shadow:0 10px 30px -12px rgba(74,21,46,.55);
  position:relative;overflow:hidden;margin-bottom:16px}}
.zb-banner:after{{content:"";position:absolute;right:-60px;bottom:-120px;width:340px;height:340px;border-radius:50%;
  border:28px solid rgba(255,255,255,.05)}}
.zb-banner-crest img{{width:104px;height:116px;object-fit:contain;filter:drop-shadow(0 6px 12px rgba(0,0,0,.35))}}
.zb-banner-main{{flex:1;min-width:0}}
.zb-kicker{{font-size:.75rem;text-transform:uppercase;letter-spacing:2px;opacity:.75;font-weight:600}}
.zb-title{{font-family:{HEAD_FONT};font-weight:800;font-size:3.1rem;line-height:1;text-transform:uppercase;
  letter-spacing:.5px;margin:4px 0 8px}}
.zb-comp{{display:flex;align-items:center;gap:8px;font-size:.9rem;opacity:.9}}
.zb-comp img{{width:22px;height:22px;object-fit:contain;background:#fff;border-radius:6px;padding:2px}}
.zb-banner-side{{display:flex;flex-direction:column;align-items:flex-end;gap:12px;z-index:1}}
.zb-chips{{display:flex;gap:10px;flex-wrap:wrap;justify-content:flex-end}}
.zb-chip{{background:rgba(255,255,255,.12);border:1px solid rgba(255,255,255,.18);border-radius:12px;padding:8px 14px;
  min-width:96px;backdrop-filter:blur(4px)}}
.zb-chip span{{display:block;font-size:.68rem;text-transform:uppercase;letter-spacing:1.2px;opacity:.75}}
.zb-chip b{{font-family:{HEAD_FONT};font-size:1.6rem;font-weight:700;line-height:1.1}}
.zb-form{{display:flex;align-items:center;gap:5px;font-size:.7rem;text-transform:uppercase;letter-spacing:1.2px}}
.zb-form > span{{opacity:.75;margin-right:4px}}
.zb-dot{{display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;border-radius:6px;
  font-size:.68rem;font-weight:700;color:#fff;letter-spacing:0}}
.zb-dot.w{{background:{GOOD}}} .zb-dot.l{{background:#DC2626}}
/* ---------- KPI cards ---------- */
.zb-kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;margin:4px 0 8px}}
.zb-kpi{{background:#fff;border:1px solid {LINE};border-radius:16px;padding:14px 16px 8px;position:relative}}
.zb-kpi-top{{display:flex;justify-content:space-between;align-items:center;gap:6px;font-size:.7rem;text-transform:uppercase;
  letter-spacing:.7px;white-space:nowrap;color:{MUTED};font-weight:600}}
.zb-kpi-val{{font-family:{HEAD_FONT};font-weight:700;font-size:2.1rem;color:{INK};line-height:1.15;margin-top:2px}}
.zb-kpi-sub{{font-size:.78rem;color:{MUTED};margin-top:-2px}}
.zb-spark{{width:100%;height:34px;margin-top:4px}}
.zb-rank{{font-family:{HEAD_FONT};font-weight:700;font-size:.95rem;padding:1px 8px;border-radius:999px;letter-spacing:0}}
.zb-rank small{{font-size:.7rem;opacity:.7}}
.zb-rank.top{{background:#DCFCE7;color:{GOOD}}} .zb-rank.mid{{background:#F1ECEA;color:{MUTED}}}
.zb-rank.low{{background:#FFE4E1;color:{BAD}}}
/* ---------- next match ---------- */
.zb-match{{background:#fff;border:1px solid {LINE};border-radius:18px;padding:16px 20px;overflow:hidden;position:relative}}
.zb-match:before{{content:"";position:absolute;left:0;right:0;top:0;height:5px;background:linear-gradient(90deg,{MAROON},{RED})}}
.zb-match-head{{display:flex;justify-content:space-between;font-size:.74rem;text-transform:uppercase;letter-spacing:1.2px;
  color:{MUTED};font-weight:600}}
.zb-count{{background:{RED_SOFT};color:{RED};padding:2px 10px;border-radius:999px}}
.zb-match-teams{{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;margin:12px 0 10px}}
.zb-match-teams .t{{display:flex;flex-direction:column;align-items:center;text-align:center;gap:4px}}
.zb-match-teams .t img{{width:74px;height:82px;object-fit:contain}}
.zb-match-teams .t b{{font-family:{HEAD_FONT};font-size:1.25rem;text-transform:uppercase;line-height:1.05}}
.zb-match-teams .t small{{color:{MUTED};font-size:.72rem;text-transform:uppercase;letter-spacing:1px}}
.zb-match-teams .vs{{font-family:{HEAD_FONT};font-weight:800;font-size:2rem;color:{MAROON};text-align:center;padding:0 14px}}
.zb-match-teams .vs small{{display:block;font-family:Inter,sans-serif;font-weight:500;font-size:.78rem;color:{MUTED};
  max-width:150px;line-height:1.3}}
.zb-cmp-head{{display:grid;grid-template-columns:1fr auto 1fr;gap:10px;font-size:.7rem;text-transform:uppercase;letter-spacing:1px;
  color:{MUTED};border-top:1px solid {LINE};padding-top:10px;margin-top:4px}}
.zb-cmp-head span:last-child{{text-align:right}} .zb-cmp-head span{{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.zb-cmp{{display:grid;grid-template-columns:70px 1fr 70px;align-items:center;padding:6px 0;border-bottom:1px dashed #EFE9E6}}
.zb-cmp:last-child{{border-bottom:0}}
.zb-cmp span{{text-align:center;font-size:.85rem;color:{MUTED}}}
.zb-cmp b{{font-family:{HEAD_FONT};font-size:1.25rem;font-weight:700;color:#A79A9E}}
.zb-cmp b:last-child{{text-align:right}}
.zb-cmp b.win{{color:{INK}}}
.zb-up{{display:flex;align-items:center;gap:12px}}
.zb-up img{{width:38px;height:42px;object-fit:contain}}
.zb-up b{{display:block;font-size:.95rem}}
.zb-up span{{display:block;font-size:.78rem;color:{MUTED}}}
/* ---------- standings ---------- */
.zb-table-wrap{{background:#fff;border:1px solid {LINE};border-radius:18px;padding:6px 8px;overflow-x:auto}}
.zb-table{{width:100%;border-collapse:collapse;font-size:.88rem}}
.zb-table th{{font-size:.68rem;text-transform:uppercase;letter-spacing:1px;color:{MUTED};font-weight:600;
  text-align:right;padding:9px 8px;border-bottom:1px solid {LINE}}}
.zb-table td{{text-align:right;padding:7px 6px;border-bottom:1px solid #F3EEEC;white-space:nowrap}}
.zb-table tr:last-child td{{border-bottom:0}}
.zb-table th.tm,.zb-table td.tm{{text-align:left}}
.zb-table td.tm{{font-weight:500;max-width:210px;overflow:hidden;text-overflow:ellipsis}}
.zb-table td.tm img{{width:22px;height:24px;object-fit:contain;vertical-align:middle;margin-right:8px}}
.zb-table td.pos{{color:{MUTED};font-weight:600;text-align:center;width:28px}}
.zb-table td.fm{{text-align:left}}
.zb-table td.fm .zb-dot{{width:9px;height:9px;font-size:0;border-radius:50%;margin-right:3px}}
.zb-table tr.me td{{background:{RED_SOFT};font-weight:700}}
.zb-table tr.me td:first-child{{box-shadow:inset 4px 0 0 {RED};color:{RED}}}
.zb-table th:first-child{{text-align:center}}
/* ---------- tabs (works with the old baseweb and the new react-aria tab markup) ---------- */
.stTabs [role="tablist"]{{gap:4px;background:#fff;border:1px solid {LINE};border-radius:14px;padding:5px;
  width:fit-content;max-width:100%;overflow-x:auto;border-bottom:1px solid {LINE}}}
.stTabs [role="tab"]{{height:38px;border-radius:10px;padding:0 18px;font-weight:600;color:{MUTED};display:flex;
  align-items:center;border:0;margin:0}}
.stTabs [role="tab"] p{{font-size:.9rem;font-weight:600;margin:0}}
.stTabs [role="tab"]:hover{{background:#F6F0EE}}
.stTabs [role="tab"][aria-selected="true"]{{background:{MAROON};color:#fff !important}}
.stTabs [role="tab"][aria-selected="true"] p{{color:#fff !important}}
.stTabs .react-aria-SelectionIndicator,.stTabs [data-baseweb="tab-highlight"],
.stTabs [data-baseweb="tab-border"]{{display:none !important}}
.stTabs [role="tabpanel"]{{padding-top:18px}}
/* ---------- cards around charts / tables ---------- */
[data-testid="stPlotlyChart"]{{background:#fff;border:1px solid {LINE};border-radius:16px;padding:10px 8px 10px}}
[data-testid="stDataFrame"]{{background:#fff;border-radius:12px}}
[data-testid="stMetric"]{{background:#fff;border:1px solid {LINE};border-radius:16px;padding:12px 16px}}
[data-testid="stMetricValue"]{{font-family:{HEAD_FONT};font-weight:700}}
/* ---------- buttons ---------- */
.stButton button{{border-radius:10px;font-weight:600}}
.stButton button[kind="primary"]{{background:{RED};border-color:{RED}}}
/* ---------- player cards ---------- */
.mx-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:14px}}
.mx-card{{border:1px solid {LINE};border-radius:18px;padding:0 0 12px;text-align:center;background:#fff;overflow:hidden;
  position:relative;transition:transform .15s,box-shadow .15s}}
.mx-card:hover{{transform:translateY(-3px);box-shadow:0 12px 24px -14px rgba(74,21,46,.45)}}
.mx-card:before{{content:"";display:block;height:58px;background:linear-gradient(120deg,{MAROON},var(--tc))}}
.mx-card .ph{{width:96px;height:96px;border-radius:50%;object-fit:cover;object-position:top center;background:#fff;
  border:4px solid #fff;margin-top:-48px;box-shadow:0 4px 12px rgba(0,0,0,.15)}}
.mx-card .nm{{font-weight:700;margin-top:6px;font-size:1rem;line-height:1.2;padding:0 8px}}
.mx-card .bi{{color:{MUTED};font-size:.78rem;font-weight:600;margin-top:1px;min-height:1em}}
.zb-fullname{{font-size:.9rem;opacity:.8;margin-top:4px;letter-spacing:.5px}}
.zb-bio{{display:flex;flex-wrap:wrap;gap:6px 18px;margin-top:12px}}
.zb-bio span{{display:flex;flex-direction:column;font-weight:700;font-size:1rem;line-height:1.15}}
.zb-bio small{{font-size:.62rem;text-transform:uppercase;letter-spacing:1.5px;opacity:.7;font-weight:600}}
.mx-card .no{{color:{RED};font-family:{HEAD_FONT};font-weight:700;font-size:1rem}}
.mx-card .net{{position:absolute;top:10px;right:10px;font-family:{HEAD_FONT};font-weight:700;font-size:.95rem;
  padding:2px 9px;border-radius:999px;background:#fff}}
.mx-card .st{{display:grid;grid-template-columns:repeat(3,1fr);margin:10px 10px 0;padding-top:8px;
  border-top:1px solid #F3EEEC;font-size:.68rem;color:{MUTED};text-transform:uppercase;letter-spacing:.6px}}
.mx-card .st b{{display:block;color:{INK};font-family:{HEAD_FONT};font-size:1.15rem;letter-spacing:0}}
.mx-strip{{display:flex;flex-wrap:wrap;gap:10px;margin:2px 0 10px}}
.mx-chip{{display:flex;align-items:center;gap:8px;border:1px solid {LINE};border-radius:999px;padding:4px 14px 4px 4px;
  font-size:.88rem;font-weight:500;background:#fff}}
.mx-chip img{{width:34px;height:34px;border-radius:50%;object-fit:cover;object-position:top center}}
.mx-unit{{display:flex;align-items:center;gap:16px;border:1px solid {LINE};border-radius:16px;padding:12px 18px;
  margin-bottom:10px;background:#fff}}
.mx-unit .faces{{display:flex}}
.mx-unit .faces img{{width:48px;height:48px;border-radius:50%;object-fit:cover;object-position:top center;
  border:3px solid #fff;background:#fff;box-shadow:0 2px 6px rgba(0,0,0,.12);transition:transform .15s}}
.mx-unit .faces a{{margin-left:-12px;display:inline-block}} .mx-unit .faces a:first-child{{margin-left:0}}
.mx-unit .faces a:hover img{{transform:translateY(-3px) scale(1.06)}}
a.mx-link,a.mx-link:hover{{text-decoration:none;color:inherit;display:block}}
a.mx-chip{{text-decoration:none;color:{INK}}} a.mx-chip:hover{{border-color:{RED};color:{RED}}}
.mx-unit .txt{{flex:1;font-size:.9rem;font-weight:600}}
.mx-unit .txt span{{font-weight:400}}
.mx-unit .net{{font-family:{HEAD_FONT};font-weight:800;font-size:1.7rem}}
.mx-games{{display:flex;gap:10px;overflow-x:auto;padding:2px 2px 10px;margin-bottom:8px}}
.mx-game{{min-width:124px;border:1px solid {LINE};border-radius:14px;padding:10px 8px;text-align:center;font-size:.76rem;
  background:#fff;border-top:4px solid var(--rc);color:{MUTED}}}
.mx-game img{{width:42px;height:46px;object-fit:contain;margin:6px 0 2px}}
.mx-game .on{{color:{INK};font-weight:600;font-size:.8rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.mx-game .sc{{font-family:{HEAD_FONT};font-weight:700;font-size:1.2rem;color:{INK}}}
/* ---------- report ---------- */
.zb-report{{background:#fff;border:1px solid {LINE};border-radius:18px;padding:18px 22px}}
.zb-report h5{{font-family:{HEAD_FONT};text-transform:uppercase;letter-spacing:1px;color:{MAROON};font-size:1.05rem;
  margin:0 0 10px}}
.zb-pb{{margin-bottom:12px}}
.zb-pb-top{{display:flex;justify-content:space-between;font-size:.85rem}}
.zb-pb-top small{{color:{MUTED};font-weight:500}}
.zb-pb-bar{{height:7px;background:#F1ECEA;border-radius:99px;margin-top:5px;overflow:hidden}}
.zb-pb-bar i{{display:block;height:100%;border-radius:99px}}
.zb-phase{{border:1px solid {LINE};border-radius:14px;padding:12px 14px;margin-bottom:10px}}
.zb-phase span{{font-size:.7rem;text-transform:uppercase;letter-spacing:1px;color:{MUTED};font-weight:600}}
.zb-phase b{{display:block;font-family:{HEAD_FONT};font-size:1.3rem;margin:2px 0}}
.zb-phase small{{color:{MUTED}}}
.zb-side-team{{display:flex;align-items:center;gap:10px;background:rgba(255,255,255,.08);border-radius:12px;padding:8px 10px;
  margin:2px 0 10px}}
.zb-side-team img{{width:36px;height:40px;object-fit:contain}}
.zb-side-team b{{font-size:.92rem}}
/* ---------- player page ---------- */
.zb-back{{display:inline-block;margin:0 0 10px;font-size:.85rem;font-weight:600;color:{MAROON} !important;
  text-decoration:none !important;background:#fff;border:1px solid {LINE};border-radius:999px;padding:5px 14px}}
.zb-back:hover{{color:{RED} !important;border-color:{RED}}}
.zb-pphoto img{{width:120px;height:120px;border-radius:50%;object-fit:cover;object-position:top center;
  border:4px solid rgba(255,255,255,.85);background:#fff;box-shadow:0 8px 20px rgba(0,0,0,.3)}}
.zb-pteam{{display:flex;align-items:center;gap:8px}} .zb-pteam img{{width:22px;height:24px;object-fit:contain}}
.zb-pnum{{font-size:2rem;opacity:.65;margin-left:6px}}
.zb-stats td{{padding:6px 8px}} .zb-stats tr.grp td{{background:#FAF7F5;font-family:{HEAD_FONT};font-weight:700;
  text-transform:uppercase;letter-spacing:1px;color:{MAROON};text-align:left;font-size:.85rem}}
.zb-stats td:first-child{{text-align:left}} .zb-stats th.pc,.zb-stats td.pc{{width:34%;text-align:left}}
.zb-pcw{{display:flex;align-items:center;gap:8px}} .zb-pcw .zb-pb-bar{{flex:1;margin:0}}
.zb-stats td.pc small{{color:{MUTED};width:22px;text-align:right}}
.zb-oos{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}}
.zb-oo{{background:#fff;border:1px solid {LINE};border-radius:16px;padding:14px 16px}}
.zb-oo.on{{border-top:4px solid {RED}}} .zb-oo.diff{{background:#FBF6F4}}
.zb-oo span{{font-size:.72rem;text-transform:uppercase;letter-spacing:1px;color:{MUTED};font-weight:600}}
.zb-oo-row{{display:flex;justify-content:space-between;margin:8px 0 4px}}
.zb-oo-row b{{display:block;font-family:{HEAD_FONT};font-size:1.7rem;line-height:1}}
.zb-oo-row small{{color:{MUTED};font-size:.72rem}}
.zb-oo em{{font-style:normal;font-size:.75rem;color:{MUTED}}}
.zb-duo{{display:flex;align-items:center;gap:12px;padding:8px 4px;border-bottom:1px solid #F3EEEC}}
.zb-duo:last-child{{border-bottom:0}}
.zb-duo img{{width:40px;height:40px;border-radius:50%;object-fit:cover;object-position:top center}}
.zb-duo div{{flex:1;font-size:.88rem;font-weight:600}} .zb-duo div small{{display:block;color:{MUTED};font-weight:400}}
.zb-duo b{{font-family:{HEAD_FONT};font-size:1.35rem}}
.zb-duo a{{color:inherit;text-decoration:none}}
</style>
"""

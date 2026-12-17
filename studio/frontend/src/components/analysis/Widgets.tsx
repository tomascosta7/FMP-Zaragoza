// Club-styled building blocks of the Analysis area (ported from app/ui.py).
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Kpi, NextGame, StandingRow, TeamHeader } from "../../analysisApi";

export const GOOD = "#15803D", BAD = "#C2410C", MUTED = "#7A6E72", RED = "#C8102E", MAROON = "#4A152E";

export function Section({ title, sub, right }: { title: string; sub?: string; right?: ReactNode }) {
  return (
    <div className="zb-sec">
      <div className="zb-sec-t">{title}</div>
      {sub && <div className="zb-sec-sub">{sub}</div>}
      {right && <div style={{ marginLeft: "auto" }}>{right}</div>}
    </div>
  );
}

export function FormDots({ form }: { form: boolean[] }) {
  return <>{form.map((w, i) => <span key={i} className={`zb-dot ${w ? "w" : "l"}`} title={w ? "Win" : "Loss"}>{w ? "W" : "L"}</span>)}</>;
}

function darker(hex: string, f = 0.45) {
  const h = hex.replace("#", "");
  const c = [0, 2, 4].map((i) => Math.round(parseInt(h.slice(i, i + 2), 16) * f).toString(16).padStart(2, "0"));
  return `#${c.join("")}`;
}

export function Banner({ h }: { h: TeamHeader }) {
  const c1 = h.home ? MAROON : darker(h.color), c2 = h.home ? RED : h.color;
  return (
    <div className="zb-banner" style={{ ["--c1" as string]: c1, ["--c2" as string]: c2 }}>
      <div className="zb-banner-crest"><img src={h.crest} alt={h.name} /></div>
      <div className="zb-banner-main">
        <div className="zb-kicker">{h.home ? "Women · Match analysis" : "Competitor · Scouting"}</div>
        <div className="zb-title">{h.name}</div>
        <div className="zb-comp"><img src={h.comp_logo} alt="" />{h.comp} · 2026-27</div>
      </div>
      <div className="zb-banner-side">
        <div className="zb-chips">
          {h.chips.map((c) => <div key={c.label} className="zb-chip"><span>{c.label}</span><b>{c.value}</b></div>)}
        </div>
        <div className="zb-form"><span>Form</span><FormDots form={h.form} /></div>
      </div>
    </div>
  );
}

function Spark({ values, color = RED }: { values: (number | null)[]; color?: string }) {
  const v = values.filter((x): x is number => x !== null);
  if (v.length < 2) return null;
  const w = 120, h = 34, lo = Math.min(...v), hi = Math.max(...v), span = hi - lo || 1;
  const pts = v.map((x, i) => [i * (w - 4) / (v.length - 1) + 2, h - 3 - (x - lo) / span * (h - 6)]);
  const path = pts.map((p) => p.map((n) => n.toFixed(1)).join(",")).join(" ");
  const last = pts[pts.length - 1];
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="zb-spark" preserveAspectRatio="none">
      <polygon points={`2,${h} ${path} ${last[0].toFixed(1)},${h}`} fill={color} fillOpacity={0.08} />
      <polyline points={path} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" />
      <circle cx={last[0]} cy={last[1]} r={3} fill={color} />
    </svg>
  );
}

export function RankBadge({ rank, n }: { rank: number; n: number }) {
  const k = Math.max(3, Math.round(n * 0.2));
  const cls = rank <= k ? "top" : rank > n - k ? "low" : "mid";
  return <span className={`zb-rank ${cls}`}>#{rank}<small>/{n}</small></span>;
}

export function KpiCards({ kpis, n }: { kpis: Kpi[]; n: number }) {
  return (
    <div className="zb-kpis">
      {kpis.map((k) => (
        <div key={k.label} className="zb-kpi">
          <div className="zb-kpi-top"><span>{k.label}</span>{k.rank > 0 && <RankBadge rank={k.rank} n={n} />}</div>
          <div className="zb-kpi-val">{k.value}</div>
          <Spark values={k.spark} />
        </div>
      ))}
    </div>
  );
}

export function NextMatch({ g, team, teamCrest, comp, onScout }: {
  g: NextGame; team: string; teamCrest: string; comp: string; onScout: () => void;
}) {
  const home = { name: g.home_game ? team : g.opp_name, crest: g.home_game ? teamCrest : g.opp_crest };
  const away = { name: g.home_game ? g.opp_name : team, crest: g.home_game ? g.opp_crest : teamCrest };
  const cnt = g.days === null ? "" : g.days > 1 ? `in ${g.days} days` : g.days === 1 ? "tomorrow" : "today";
  return (
    <div className="zb-match">
      <div className="zb-match-head"><span>{comp}{g.phase ? ` · ${g.phase}` : ""} · Round {g.round}</span><span className="zb-count">{cnt}</span></div>
      <div className="zb-match-teams">
        <div className="t"><img src={home.crest} alt="" /><b>{home.name}</b><small>Home</small></div>
        <div className="vs">VS<small>{g.when}</small></div>
        <div className="t"><img src={away.crest} alt="" /><b>{away.name}</b><small>Away</small></div>
      </div>
      {g.compare && <>
        <div className="zb-cmp-head"><span>{team.split(" ").pop()}</span><span>Season comparison</span><span>{g.opp_name.split(" ").pop()}</span></div>
        {g.compare.map(([lab, a, b, better]) => (
          <div key={lab} className="zb-cmp"><b className={better ? "win" : ""}>{a}</b><span>{lab}</span><b className={better ? "" : "win"}>{b}</b></div>
        ))}
      </>}
      <button className="zb-btn primary" onClick={onScout}>Scout {g.opp_name}</button>
    </div>
  );
}

export function Upcoming({ games, onScout }: { games: NextGame[]; onScout: (opp: string) => void }) {
  return (
    <div className="zb-report" style={{ padding: "8px 18px" }}>
      {games.map((g) => (
        <div key={g.game_id} className="zb-uprow">
          <div className="zb-up"><img src={g.opp_crest} alt="" /><div>
            <b>{g.home_game ? "vs" : "@"} {g.opp_name}</b><span>R{g.round} · {g.when}</span>
            {g.opp_net !== null && <span>#{g.opp_pos ?? "–"} in the table · Net {g.opp_net > 0 ? "+" : ""}{g.opp_net.toFixed(1)}</span>}
          </div></div>
          <button className="zb-btn" onClick={() => onScout(g.opp)}>Scout</button>
        </div>
      ))}
    </div>
  );
}

export function Standings({ rows }: { rows: StandingRow[] }) {
  const sign = (v: number) => `${v > 0 ? "+" : ""}${v.toFixed(1)}`;
  return (
    <div className="zb-table-wrap">
      <table className="zb-table">
        <thead><tr><th>#</th><th className="tm">Team</th><th>W</th><th>L</th><th>Win%</th>
          <th title="Point differential per game">+/-</th><th>Net</th><th>Last 5</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.team} className={r.me ? "me" : ""}>
              <td className="pos">{r.pos}</td>
              <td className="tm"><img src={r.crest} alt="" />{r.name}</td>
              <td>{r.W}</td><td>{r.L}</td><td>{r.win_pct.toFixed(0)}%</td><td>{sign(r.diff)}</td>
              <td style={{ color: r.net >= 0 ? GOOD : BAD, fontWeight: 600 }}>{sign(r.net)}</td>
              <td className="fm"><FormDots form={(r.last5 || "").split("").map((c) => c === "W")} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: [T, string][]; value: T; onChange: (t: T) => void }) {
  return (
    <div className="zb-tabs" role="tablist">
      {tabs.map(([k, label]) => (
        <button key={k} role="tab" aria-selected={value === k} className={value === k ? "on" : ""} onClick={() => onChange(k)}>{label}</button>
      ))}
    </div>
  );
}

export function Segmented<T extends string>({ options, value, onChange }: { options: [T, string][]; value: T; onChange: (v: T) => void }) {
  return (
    <div className="zb-seg">
      {options.map(([k, l]) => <button key={k} className={value === k ? "on" : ""} onClick={() => onChange(k)}>{l}</button>)}
    </div>
  );
}

export function Caption({ children }: { children: ReactNode }) {
  return <div className="zb-caption">{children}</div>;
}

// ---------------------------------------------------------------- matchday hero (next game, broadcast style)
const MONTHS: Record<string, number> = { jan: 0, feb: 1, mar: 2, apr: 3, may: 4, jun: 5, jul: 6, aug: 7, sep: 8, oct: 9, nov: 10, dec: 11 };
function kickoff(when: string): Date | null {
  let m = when.match(/(\d{2})\/(\d{2})\/(\d{4})\s+(\d{1,2}):(\d{2})/);            // FEB: "Sáb 19/12/2026 21:00"
  if (m) return new Date(+m[3], +m[2] - 1, +m[1], +m[4], +m[5]);
  m = when.match(/(\d{1,2})\s+([A-Za-z]{3})\w*\s+(\d{4})(?:\s+(\d{1,2}):(\d{2}))?/); // FIBA: "Thu 07 Jan 2027 20:00"
  if (m && MONTHS[m[2].toLowerCase()] !== undefined)
    return new Date(+m[3], MONTHS[m[2].toLowerCase()], +m[1], m[4] ? +m[4] : 0, m[5] ? +m[5] : 0);
  return null;
}
const LOWER_BETTER = new Set(["Def. rating", "Turnover %"]);

export function MatchHero({ g, team, teamCrest, comp, record, onScout }: {
  g: NextGame; team: string; teamCrest: string; comp: string; record?: string; onScout: () => void;
}) {
  const ko = kickoff(g.when);
  const ms = ko ? ko.getTime() - Date.now() : null;
  const d = ms !== null && ms > 0 ? Math.floor(ms / 864e5) : g.days ?? null;
  const h = ms !== null && ms > 0 ? Math.floor((ms % 864e5) / 36e5) : null;
  const us = { name: team, crest: teamCrest, sub: record ?? "" };
  const them = { name: g.opp_name, crest: g.opp_crest, sub: g.opp_pos ? `#${g.opp_pos} in the table` : "" };
  const [left, right] = g.home_game ? [us, them] : [them, us];
  const rows = (g.compare ?? []).filter(([lab]) => lab !== "Position").map(([lab, a, b]) => {
    const x = parseFloat(a), y = parseFloat(b);
    const aWins = LOWER_BETTER.has(lab) ? x <= y : x >= y;
    const gap = Math.abs(x - y) / (Math.abs(x) + Math.abs(y) || 1);
    const loser = Math.max(12, Math.round(100 * (1 - gap)));
    return { lab, a, b, wa: aWins ? 100 : loser, wb: aWins ? loser : 100, aWins };
  });
  return (
    <section className="hero">
      <div className="hero-top">
        <span className="hero-kicker">Next match · {comp}{g.phase ? ` · ${g.phase}` : ""} · Round {g.round}</span>
        <span className="hero-pill">{g.when}</span>
      </div>
      <div className="hero-teams">
        <div className="hero-team"><img src={left.crest} alt="" /><div><b>{left.name}</b><small>{left.sub}</small></div></div>
        <div className="hero-clock">
          {d !== null && <div className="hero-count">{d}<small>D</small>{h !== null && <>{String(h).padStart(2, "0")}<small>H</small></>}</div>}
          <span>{d === 0 ? "Game day" : "to tip-off"}</span>
          <button className="hero-btn" onClick={onScout}>Scout {g.opp_name} →</button>
        </div>
        <div className="hero-team right"><div><b>{right.name}</b><small>{right.sub}</small></div><img src={right.crest} alt="" /></div>
      </div>
      {rows.length > 0 && (
        <div className="hero-duel">
          {rows.map((r) => (
            <div key={r.lab} className="duel-row">
              <b className={r.aWins ? "w" : ""}>{r.a}</b>
              <div className="bar l"><i style={{ width: `${r.wa}%` }} className={r.aWins ? "w" : ""} /></div>
              <span>{r.lab}</span>
              <div className="bar r"><i style={{ width: `${r.wb}%` }} className={r.aWins ? "" : "w"} /></div>
              <b className={r.aWins ? "" : "w"}>{r.b}</b>
            </div>
          ))}
          <div className="duel-legend"><span>{team}</span><span>{g.opp_name}</span></div>
        </div>)}
    </section>
  );
}

// ---------------------------------------------------------------- player cards ("cromo" style)
export type CardPlayer = { license: string; name: string; number: string | null; photo: string; pos?: string;
  pts?: number | null; reb?: number | null; ast?: number | null; net?: number | null; gp?: number };
export function PlayerCards({ players, color, href }: { players: CardPlayer[]; color: string; href: (p: CardPlayer) => string }) {
  const f = (v?: number | null) => (v === null || v === undefined ? "–" : v.toFixed(1));
  return (
    <div className="pcards">
      {players.map((p) => (
        <Link key={p.license} to={href(p)} className="pcard" style={{ ["--tc" as string]: color }}>
          <div className="pcard-top">
            <span className="pcard-no">{p.number ?? ""}</span>
            {p.pos && <span className="pcard-pos">{p.pos}</span>}
            {p.net !== undefined && p.net !== null && <span className={`pcard-net ${p.net >= 0 ? "up" : "down"}`}
              title="On-court net rating">{p.net > 0 ? "+" : ""}{p.net.toFixed(1)}</span>}
            <img src={p.photo} alt={p.name} loading="lazy" />
          </div>
          <div className="pcard-body">
            <b>{p.name}</b>
            <div className="pcard-st">
              <span><b>{f(p.pts)}</b>PTS</span><span><b>{f(p.reb)}</b>REB</span><span><b>{f(p.ast)}</b>AST</span>
            </div>
          </div>
        </Link>
      ))}
    </div>
  );
}

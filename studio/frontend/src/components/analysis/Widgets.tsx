// Club-styled building blocks of the Analysis area (ported from app/ui.py).
import type { ReactNode } from "react";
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
          <div className="zb-kpi-top"><span>{k.label}</span><RankBadge rank={k.rank} n={n} /></div>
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

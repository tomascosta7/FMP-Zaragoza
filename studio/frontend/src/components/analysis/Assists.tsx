// Assist networks: who creates baskets for whom (official play-by-play, every game of the season).
import { useState } from "react";
import { Link } from "react-router-dom";
import { Caption, Section, Segmented } from "./Widgets";
import { useData } from "./Tracking";
import "./tracking.css";
import "./assists.css";

type Person = { license: string; name: string; photo: string };
type Pair = { passer: string; scorer: string; n: number; two: number; three: number; ft: number };
type Dot = { x: number; y: number; three: boolean; passer: string; scorer: string };
type Zone = { label: string; n: number };
type TeamA = { players: (Person & { given: number; got: number })[]; pairs: Pair[]; assists: number; games: number; unlinked: number;
  assisted_pct: number; league_pct: number; top3_pct: number; zones: Zone[]; dots: Dot[] };
type PlayerA = { given: number; got: number; to: (Person & { n: number })[]; from: (Person & { n: number })[];
  to_kinds: Record<"2pt" | "3pt" | "ft", number>; made: number; made_assisted: number; team_share: number | null;
  zones_out: Zone[]; zones_in: Zone[]; dots_out: Dot[]; dots_in: Dot[] };

const RED = "#C8102E", BLUE = "#2F6690", INK = "#1D0D12";
const href = (lic: string, comp: string) => `/player/${lic}?comp=${encodeURIComponent(comp)}`;

// ---------------------------------------------------------------- half court with the assisted baskets
function BasketMap({ dots, color }: { dots: Dot[]; color: string }) {
  const y = (v: number) => 11 - v, dx = 6.6, arcY = 1.575 + Math.sqrt(6.75 ** 2 - dx ** 2);
  const line = { stroke: "#B9A6AA", strokeWidth: 0.06, fill: "none" } as const;
  return (
    <svg className="as-court" viewBox="-0.2 -0.2 15.4 11.4" role="img" aria-label={`${dots.length} assisted baskets on the court`}>
      <rect x={0} y={0} width={15} height={11} {...line} />
      <rect x={5.05} y={y(5.8)} width={4.9} height={5.8} {...line} fill="#FAF3F2" />
      <path d={`M 5.7 ${y(5.8)} A 1.8 1.8 0 0 1 9.3 ${y(5.8)}`} {...line} />
      <path d={`M 0.9 11 L 0.9 ${y(arcY)} A 6.75 6.75 0 0 1 14.1 ${y(arcY)} L 14.1 11`} {...line} />
      <path d={`M 6.25 ${y(1.575)} A 1.25 1.25 0 0 1 8.75 ${y(1.575)}`} {...line} />
      <line x1={6.6} x2={8.4} y1={y(1.2)} y2={y(1.2)} stroke={INK} strokeWidth={0.1} />
      <circle cx={7.5} cy={y(1.575)} r={0.23} stroke={RED} strokeWidth={0.07} fill="none" />
      {dots.filter((d) => d.y < 11).map((d, i) => <circle key={i} cx={d.x} cy={y(d.y)} r={0.17} fill={color} fillOpacity={0.55} stroke="#fff" strokeWidth={0.03} />)}
    </svg>);
}

function ZoneRows({ zones, color }: { zones: Zone[]; color: string }) {
  const t = zones.reduce((s, z) => s + z.n, 0) || 1;
  return <div className="as-zones">{zones.map((z) => (
    <div key={z.label}><span>{z.label}</span><div className="tk-mubar"><i style={{ width: `${(100 * z.n) / t}%`, background: color }} /></div><b>{Math.round((100 * z.n) / t)}%</b></div>))}</div>;
}

// ---------------------------------------------------------------- the network
function Network({ d, min, sel, onSel }: { d: TeamA; min: number; sel: string | null; onSel: (l: string | null) => void }) {
  const [over, setOver] = useState<string | null>(null);
  const on = over ?? sel;
  const W = 820, H = 640, C = W / 2, M = H / 2, R = 240;
  const ps = d.players, most = Math.max(1, ...ps.map((p) => p.given)), top = Math.max(1, ...d.pairs.map((p) => p.n));
  const pos = new Map(ps.map((p, i) => {
    const a = (2 * Math.PI * i) / ps.length - Math.PI / 2;
    return [p.license, { x: C + R * Math.cos(a), y: M + R * Math.sin(a), side: Math.cos(a) > 0.3 ? 1 : Math.cos(a) < -0.3 ? -1 : 0, r: 17 + 15 * Math.sqrt(p.given / most) }];
  }));
  const edges = d.pairs.filter((p) => (on ? p.passer === on || p.scorer === on : p.n >= min)).slice().reverse();
  const near = new Set(edges.flatMap((e) => [e.passer, e.scorer]));
  return (
    <svg className="as-net" viewBox={`0 0 ${W} ${H}`} role="group" aria-label="Assist network" onClick={() => onSel(null)}>
      {edges.map((e) => {
        const a = pos.get(e.passer)!, b = pos.get(e.scorer)!;
        const vx = b.x - a.x, vy = b.y - a.y, len = Math.hypot(vx, vy) || 1;
        // each direction bends to its own side, so A→B and B→A never overlap
        const qx = (a.x + b.x) / 2 - (vy / len) * len * 0.13, qy = (a.y + b.y) / 2 + (vx / len) * len * 0.13;
        const w = 1.2 + 8 * (e.n / top), head = 6 + w * 1.2;
        const s = Math.hypot(qx - a.x, qy - a.y), t = Math.hypot(b.x - qx, b.y - qy);
        const ux = (b.x - qx) / t, uy = (b.y - qy) / t;
        const x1 = a.x + ((qx - a.x) / s) * (a.r + 2), y1 = a.y + ((qy - a.y) / s) * (a.r + 2);
        const tx = b.x - ux * (b.r + 3), ty = b.y - uy * (b.r + 3), hx = tx - ux * head, hy = ty - uy * head;
        const color = on && e.scorer === on ? BLUE : RED;
        return (
          <g key={`${e.passer}-${e.scorer}`} opacity={on ? 0.85 : 0.25 + 0.6 * (e.n / top)}>
            <path d={`M ${x1} ${y1} Q ${qx} ${qy} ${hx} ${hy}`} fill="none" stroke={color} strokeWidth={w} />
            <path d={`M ${tx} ${ty} L ${hx - uy * head * 0.55} ${hy + ux * head * 0.55} L ${hx + uy * head * 0.55} ${hy - ux * head * 0.55} Z`} fill={color} />
            <title>{`${ps.find((p) => p.license === e.passer)?.name} → ${ps.find((p) => p.license === e.scorer)?.name}: ${e.n}`}</title>
          </g>);
      })}
      {ps.map((p) => {
        const { x, y, r, side } = pos.get(p.license)!, up = y < M, off = on !== null && on !== p.license && !near.has(p.license);
        // names go outside the circle, so they never cover a photo or an arrow
        const lx = x + side * (r + 9), ly = side ? y - 2 : up ? y - r - 21 : y + r + 17;
        const anchor = side > 0 ? "start" : side < 0 ? "end" : "middle";
        return (
          <g key={p.license} className="as-node" opacity={off ? 0.3 : 1} tabIndex={0} role="button" aria-pressed={sel === p.license}
            aria-label={`${p.name}: ${p.given} assists, scored ${p.got} assisted baskets`}
            onMouseEnter={() => setOver(p.license)} onMouseLeave={() => setOver(null)}
            onKeyDown={(ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); onSel(sel === p.license ? null : p.license); } }}
            onClick={(ev) => { ev.stopPropagation(); onSel(sel === p.license ? null : p.license); }}>
            <clipPath id={`as-${p.license}`}><circle cx={x} cy={y} r={r} /></clipPath>
            <circle cx={x} cy={y} r={r} fill="#F6EEEC" />
            <image href={p.photo} x={x - r} y={y - r} width={2 * r} height={2.6 * r} preserveAspectRatio="xMidYMin slice" clipPath={`url(#as-${p.license})`} />
            <circle cx={x} cy={y} r={r} fill="none" stroke={on === p.license ? RED : "#fff"} strokeWidth={3} />
            <text x={lx} y={ly} textAnchor={anchor}>{p.name}</text>
            <text x={lx} y={ly + 15} textAnchor={anchor} className="sm">{p.given} ast</text>
          </g>);
      })}
    </svg>);
}

export function TeamAssists({ q }: { q: { comp: string; team: string; games: string } }) {
  const d = useData<TeamA>("/api/analysis/assists/team", q);
  const [sel, setSel] = useState<string | null>(null);
  const [min, setMin] = useState<number | null>(null);
  if (d === undefined) return <div className="zb-loading">Loading…</div>;
  if (!d || d.assists === 0) return <div className="zb-loading">No assists in these games.</div>;
  const top = d.pairs[0]?.n ?? 1;
  const auto = Math.max(1, d.pairs[Math.min(17, d.pairs.length - 1)]?.n ?? 1), m = Math.min(min ?? auto, top);
  const who = new Map(d.players.map((p) => [p.license, p])), me = sel ? who.get(sel) : undefined;
  const list = d.pairs.filter((p) => !me || p.passer === sel || p.scorer === sel).slice(0, 10);
  const dots = me ? d.dots.filter((x) => x.passer === sel) : d.dots;
  return (
    <>
      <div className="tk-gs as-three">
        <div className="tk-g"><span>Assists</span><b>{d.assists}<small>{(d.assists / Math.max(1, d.games)).toFixed(1)} per game</small></b></div>
        <div className="tk-g"><span>Baskets that came from an assist</span><b>{d.assisted_pct.toFixed(1)}%<small>average team {d.league_pct.toFixed(1)}%</small></b></div>
        <div className="tk-g"><span>Made by the top 3 passers</span><b>{d.top3_pct}%<small>of the team's assists</small></b></div>
      </div>
      <div className="tk-two as-main">
        <div className="as-side">
        <div className="tk-card">
          <div className="tk-row"><h4>Who assists whom</h4>
            {me ? <button type="button" className="as-clear" onClick={() => setSel(null)}>Show everyone</button> : top > 1 && (
              <label className="as-min">At least <b>{m}</b><input type="range" min={1} max={top} value={m} onChange={(e) => setMin(+e.target.value)} aria-label="Minimum assists per pair" /></label>)}</div>
          <Network d={d} min={m} sel={me ? sel : null} onSel={setSel} />
          <Caption>{me ? <><b style={{ color: RED }}>Red</b>: {me.name} assists. <b style={{ color: BLUE }}>Blue</b>: she scores.</>
            : "Arrow: from the passer to the scorer. Thicker = more assists, bigger photo = more assists made. Click a player to see only hers."}</Caption>
        </div>
          <div className="tk-card">
            <h4>{me ? `Baskets ${me.name} creates` : "Baskets created by assists"}</h4>
            <div className="as-where"><BasketMap dots={dots} color={RED} />
            {!me && <ZoneRows zones={d.zones} color={RED} />}</div>
          </div>
        </div>
        <div className="as-side">
          <div className="tk-card">
            <h4>{me ? `Connections of ${me.name}` : "Best connections"}</h4>
            {list.map((p) => { const a = who.get(p.passer)!, b = who.get(p.scorer)!; return (
              <div key={p.passer + p.scorer} className="as-pair">
                <Link to={href(a.license, q.comp)}><img src={a.photo} alt="" />{a.name}</Link><em>→</em>
                <Link to={href(b.license, q.comp)}><img src={b.photo} alt="" />{b.name}</Link>
                <small>{[p.two && `${p.two}× 2pt`, p.three && `${p.three}× 3pt`, p.ft && `${p.ft}× FT`].filter(Boolean).join(" · ")}</small><b>{p.n}</b>
              </div>); })}
          </div>
        </div>
      </div>
      <Caption>Official play-by-play. Assists that led to free throws count in the network but have no place on the court.
        {d.unlinked > 0 && ` ${d.unlinked} assist${d.unlinked > 1 ? "s have" : " has"} no scorer in the official data.`} Passes without an assist are not in the official data.</Caption>
    </>);
}

// ---------------------------------------------------------------- player page
function Mates({ rows, color, comp, empty }: { rows: (Person & { n: number })[]; color: string; comp: string; empty: string }) {
  const max = Math.max(1, ...rows.map((r) => r.n));
  if (!rows.length) return <div className="tk-empty">{empty}</div>;
  return <>{rows.map((r) => (
    <Link key={r.license} to={href(r.license, comp)} className="tk-mu"><img src={r.photo} alt="" /><span>{r.name}</span>
      <div className="tk-mubar"><i style={{ width: `${(100 * r.n) / max}%`, background: color }} /></div><b>{r.n}</b></Link>))}</>;
}

export function PlayerAssists({ comp, lic, color }: { comp: string; lic: string; color: string }) {
  const d = useData<PlayerA>("/api/analysis/assists/player", { comp, lic });
  const [side, setSide] = useState<"out" | "in">("out");
  if (!d) return null;
  const dots = side === "out" ? d.dots_out : d.dots_in;
  return (
    <>
      <Section title="Assist network" sub="official play-by-play · every game of the season" />
      <div className="as-player">
        <div className="tk-card"><div className="tk-row"><h4>She assists</h4><span className="as-n"><b>{d.given}</b> assists{d.team_share !== null && ` · ${d.team_share}% of the team's in her games`}</span></div>
          <Mates rows={d.to} color={color} comp={comp} empty="No assists yet." /></div>
        <div className="tk-card"><div className="tk-row"><h4>Assisted by</h4><span className="as-n"><b>{d.made_assisted}</b> of {d.made} baskets assisted</span></div>
          <Mates rows={d.from} color={BLUE} comp={comp} empty="No assisted baskets yet." /></div>
        <div className="tk-card"><div className="tk-row"><h4>Where</h4>
          <Segmented options={[["out", "She creates"], ["in", "She scores"]]} value={side} onChange={setSide} /></div>
          <BasketMap dots={dots} color={side === "out" ? color : BLUE} />
          <Caption>{side === "out" ? "Baskets of team-mates after her pass." : "Her baskets after a team-mate's pass."}</Caption></div>
      </div>
    </>);
}

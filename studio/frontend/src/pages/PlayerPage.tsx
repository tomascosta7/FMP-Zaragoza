// Analysis area: full profile of one player (opened from the roster, lineups or partners).
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import Plot from "../components/Plot";
import { getJSON, type Fig, type Kpi } from "../analysisApi";
import { BAD, Caption, GOOD, KpiCards, MAROON, MUTED, RED, Section, Segmented } from "../components/analysis/Widgets";
import { PlayerAssists } from "../components/analysis/Assists";
import { PlayerTracking } from "../components/analysis/Tracking";
import { useComp } from "./TeamPage";

type Row = [string, string, string, number | null];
type Rating = { ORtg: number; DRtg: number; Net: number; poss: number };
type Player = {
  license: string; name: string; full_name: string; number: string | null; team: string; team_name: string; crest: string;
  home: boolean; color: string; comp_logo: string; photo: string; chips: { label: string; value: string }[];
  bio: { label: string; value: string }[]; kpis: Kpi[]; n_ref: number; kpi_note: string; radar: Fig;
  groups: { title: string; rows: Row[] }[]; court: Fig; zones: Fig; mix: Fig; shot_summary: string; gamelog_fig: Fig;
  gamelog: { game: string; result: string; min: number; pts: number; reb: number; ast: number; stl: number; blk: number;
    tov: number; fg: string; fg3: string; ft: string; pm: number }[];
  on: Rating; off: Rating; partners: { license: string; name: string; photo: string; poss: number; net: number }[];
  phases: Fig; mates: { license: string; name: string }[]; note: string;
  teams: { team: string; name: string; crest: string; gp: number }[];
};

const tier = (p: number) => (p >= 66.7 ? GOOD : p >= 33.3 ? "#D97706" : BAD);
const sgn = (v: number) => `${v > 0 ? "+" : ""}${v.toFixed(1)}`;

function darker(hex: string, f = 0.45) {
  const h = hex.replace("#", "");
  return "#" + [0, 2, 4].map((i) => Math.round(parseInt(h.slice(i, i + 2), 16) * f).toString(16).padStart(2, "0")).join("");
}

function OnOff({ on, off }: { on: Rating; off: Rating }) {
  const card = (t: string, d: Rating, cls = "") => (
    <div className={`zb-oo ${cls}`}><span>{t}</span>
      <div className="zb-oo-row"><div><b>{d.ORtg.toFixed(1)}</b><small>ORtg</small></div><div><b>{d.DRtg.toFixed(1)}</b><small>DRtg</small></div>
        <div><b style={{ color: d.Net >= 0 ? GOOD : BAD }}>{sgn(d.Net)}</b><small>Net</small></div></div>
      <em>{d.poss} possessions</em></div>);
  const dO = on.ORtg - off.ORtg, dD = on.DRtg - off.DRtg, dN = on.Net - off.Net;
  return (
    <div className="zb-oos">
      {card("On court", on, "on")}{card("Off court", off)}
      <div className="zb-oo diff"><span>Impact (on − off)</span>
        <div className="zb-oo-row"><div><b style={{ color: dO >= 0 ? GOOD : BAD }}>{sgn(dO)}</b><small>ORtg</small></div>
          <div><b style={{ color: dD <= 0 ? GOOD : BAD }}>{sgn(dD)}</b><small>DRtg</small></div>
          <div><b style={{ color: dN >= 0 ? GOOD : BAD }}>{sgn(dN)}</b><small>Net</small></div></div>
        <em>per 100 possessions</em></div>
    </div>);
}

export default function PlayerPage() {
  const { lic } = useParams();
  const [comp] = useComp();
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const team = sp.get("team") ?? undefined;   // a player who changed team: which team's numbers to show
  const [p, setP] = useState<Player | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    setP(null);
    getJSON<Player>("/api/analysis/player", { comp, lic, team }).then(setP).catch((e) => setErr(String(e)));
  }, [comp, lic, team]);
  if (!p) return <div className="zb-page"><div className="zb-loading">{err ? `Could not load: ${err}` : "Loading…"}</div></div>;
  const c1 = p.home ? MAROON : darker(p.color), c2 = p.home ? RED : p.color;
  const back = p.home ? `/?comp=${encodeURIComponent(comp)}` : `/competitors?comp=${encodeURIComponent(comp)}&team=${encodeURIComponent(p.team)}`;
  const q = (t: string) => `comp=${encodeURIComponent(comp)}&team=${encodeURIComponent(t)}`;
  const go = (l: string, t: string = p.team) => nav(`/player/${l}?${q(t)}`);
  return (
    <div className="zb-page">
      <div className="zb-pagebar">
        <Link className="zb-back" to={back}>← Back to {p.team_name}</Link>
        <div className="zb-teampick" style={{ marginLeft: "auto" }}>
          <img src={p.crest} alt="" />
          <select value={p.license} onChange={(e) => go(e.target.value)}>
            {p.mates.map((m) => <option key={m.license} value={m.license}>{m.name}</option>)}
          </select>
        </div>
      </div>
      {p.teams.length > 1 && (
        <div className="zb-pteams">
          <span>This season with</span>
          <Segmented options={p.teams.map((t) => [t.team, `${t.name} · ${t.gp} G`] as [string, string])}
            value={p.team} onChange={(t) => go(p.license, t)} />
        </div>)}
      <section className="phero" style={{ ["--c1" as string]: c1, ["--c2" as string]: c2 }}>
        <div className="phero-main">
          <div className="phero-team"><img src={p.crest} alt="" />{p.team_name}<span>·</span><img src={p.comp_logo} alt="" className="cl" />{comp} 2026–27</div>
          <h1 className="phero-name">{p.name}</h1>
          {p.full_name && <div className="phero-full">{p.full_name}</div>}
          <div className="phero-bio">{p.bio.map((b) => <span key={b.label}><small>{b.label}</small>{b.value}</span>)}</div>
          <div className="phero-stats">
            {p.kpis.slice(0, 3).map((k) => <div key={k.label}><b>{k.value}</b><small>{k.label} / G</small></div>)}
            {p.chips.map((c) => <div key={c.label} className="sm"><b>{c.value}</b><small>{c.label}</small></div>)}
          </div>
        </div>
        <div className="phero-photo">
          {p.number && <span className="phero-no">{p.number}</span>}
          <img src={p.photo} alt={p.name} />
        </div>
      </section>
      <KpiCards kpis={p.kpis.map((k) => ({ ...k, rank: k.rank ?? 0 }))} n={p.n_ref} />
      <Caption>{p.kpi_note}</Caption>

      <Section title="Profile" sub="league percentiles · 100 = best" />
      <div className="zb-two" style={{ gridTemplateColumns: "1fr 1.25fr", alignItems: "start" }}>
        <div><div className="zb-chart"><Plot fig={p.radar} /></div>
          <Caption>Each axis averages the percentiles of its stats (per 40 min and rates). Shooting % needs ≥ 15 three-point attempts.</Caption></div>
        <div className="zb-table-wrap"><table className="zb-table zb-stats">
          <thead><tr><th className="tm">Stat</th><th>Per game</th><th>Per 40 / rate</th><th className="pc">League percentile</th></tr></thead>
          <tbody>{p.groups.map((g) => [
            <tr key={g.title} className="grp"><td colSpan={4}>{g.title}</td></tr>,
            ...g.rows.map(([lab, a, b, pct]) => (
              <tr key={g.title + lab}><td>{lab}</td><td>{a}</td><td>{b}</td><td className="pc">
                {pct !== null && <div className="zb-pcw"><div className="zb-pb-bar"><i style={{ width: `${Math.max(pct, 3)}%`, background: tier(pct) }} /></div><small>{pct.toFixed(0)}</small></div>}
              </td></tr>))])}</tbody></table></div>
      </div>

      <Section title="Shooting" sub="every field-goal attempt of the season" />
      <div className="zb-two" style={{ gridTemplateColumns: "1fr 1.1fr" }}>
        <div><div className="zb-chart"><Plot fig={p.court} /></div><Caption>{p.shot_summary}</Caption></div>
        <div style={{ display: "grid", gap: 12 }}><div className="zb-chart"><Plot fig={p.zones} /></div><div className="zb-chart"><Plot fig={p.mix} /></div></div>
      </div>

      <PlayerAssists comp={comp} lic={p.license} color={p.home ? RED : p.color} />

      <PlayerTracking comp={comp} lic={p.license} color={p.home ? RED : p.color} name={p.name} />

      <Section title="Game log" sub="game by game" />
      <div className="zb-chart"><Plot fig={p.gamelog_fig} /></div>
      <div className="zb-table-wrap" style={{ marginTop: 12 }}><table className="zb-table">
        <thead><tr><th className="tm">Game</th><th>Result</th><th>MIN</th><th>PTS</th><th>REB</th><th>AST</th><th>STL</th><th>BLK</th>
          <th>TOV</th><th>FG</th><th>3P</th><th>FT</th><th>+/-</th></tr></thead>
        <tbody>{p.gamelog.map((g) => (
          <tr key={g.game}><td className="tm">{g.game}</td><td>{g.result}</td><td>{g.min}</td><td><b>{g.pts}</b></td><td>{g.reb}</td>
            <td>{g.ast}</td><td>{g.stl}</td><td>{g.blk}</td><td>{g.tov}</td><td>{g.fg}</td><td>{g.fg3}</td><td>{g.ft}</td>
            <td style={{ color: g.pm >= 0 ? GOOD : BAD, fontWeight: 600 }}>{g.pm > 0 ? "+" : ""}{g.pm}</td></tr>))}</tbody></table></div>

      <Section title="On / off court" sub="team ratings per 100 possessions" />
      <OnOff on={p.on} off={p.off} />
      <div className="zb-two" style={{ marginTop: 8 }}>
        <div><Section title="Best partners" sub="net rating with both on court · min. 60 possessions" />
          <div className="zb-report">{p.partners.length === 0 ? "Not enough possessions yet." : p.partners.map((m) => (
            <div key={m.license} className="zb-duo"><Link to={`/player/${m.license}?${q(p.team)}`}><img src={m.photo} alt="" /></Link>
              <div><Link to={`/player/${m.license}?${q(p.team)}`}>{m.name}</Link><small>{m.poss} possessions together</small></div>
              <b style={{ color: m.net >= 0 ? GOOD : BAD }}>{sgn(m.net)}</b></div>))}</div></div>
        <div><Section title="Points by game phase" sub="share of her points vs league players" />
          <div className="zb-chart"><Plot fig={p.phases} /></div></div>
      </div>
      <Caption><span style={{ color: MUTED }}>{p.note}</span></Caption>
    </div>
  );
}

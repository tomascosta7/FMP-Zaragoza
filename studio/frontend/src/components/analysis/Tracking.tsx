// Tracking on the player and team pages: own data, rebuilt from broadcast video (few games so far).
import { useEffect, useId, useState } from "react";
import { Link } from "react-router-dom";
import { getJSON } from "../../analysisApi";
import { Court } from "../Court";
import { Caption, Section, Segmented } from "./Widgets";
import "./tracking.css";

type N = number | null | undefined;
type Count = { label: string; n: number };
type Person = { player_id: number | string; license: string | null; name: string; photo: string };
type Zones = { walk: number; jog: number; run: number; sprint: number };
type Heat = number[][] | null | undefined;
type Sample = { tracking: { label: string; periods: string }[]; screens: { label: string; periods: string; possessions: number }[] };
type PScreens = { handler: number; handler_faced: Count[]; screener: number; screener_action: Count[]; on_ball_def: number;
  on_ball_route: Count[]; big_def: number; big_coverage: Count[] };
type PlayerT = { live_s: number; enough: boolean; m_per_min?: N; fast_kmh?: N; zones?: Zones; space_off_m?: N; gap_def_m?: N;
  matchups: (Person & { share: number; seconds: number })[]; heat_off?: Heat; heat_def?: Heat; screens?: PScreens;
  ref: Record<string, [number, number, number]>; ref_n: number; zones_def: Record<string, [number, number]>; sample: Sample };
type TeamT = { live_s?: number; m_per_min?: N; area_off?: N; area_def?: N; gap_off?: N; named_share?: number; heat_off?: Heat; heat_def?: Heat;
  poss_watched?: number; opp: { name: string; area_off: N; area_def: N; gap_off: N; m_per_min: N } | null; sample: Sample;
  screens: { off_n: number; off_faced: Count[]; def_n: number; def_used: Count[]; def_route: Count[]; off_action: Count[];
    handlers: (Person & { n: number })[] } | null;
  squad: (Person & { live_s: number; m_per_min: N; fast_kmh: N; zones?: Zones; space_off_m: N; gap_def_m: N; top: (Person & { share: number }) | null })[] };

const f1 = (v: N) => (v === null || v === undefined ? "–" : v.toFixed(1));
const f0 = (v: N) => (v === null || v === undefined ? "–" : String(Math.round(v)));
const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
const ZONE = [["walk", "Walk", "#E7D9D5"], ["jog", "Jog", "#E9A9A9"], ["run", "Run", "#D4475C"], ["sprint", "Sprint", "#5A0F1F"]] as const;
const COV: Record<string, string> = { drop: "#5A0F1F", switch: "#C8102E", ice: "#2F6690", hedge: "#D97706", trap: "#1D0D12", level: "#8C6A73",
  over: "#5A0F1F", under: "#C98A94", denied: "#2F6690", roll: "#5A0F1F", pop: "#C8102E", "short roll": "#D97706", "re-screen": "#8C6A73",
  slip: "#2F6690", other: "#BFB0B5", unsure: "#DDD2D0" };

export function useData<T>(path: string, params: Record<string, string>) {
  const [d, setD] = useState<T | null | undefined>(undefined);
  const key = path + JSON.stringify(params);
  useEffect(() => {
    let alive = true;
    setD(undefined);
    getJSON<T | null>(path, params).then((x) => alive && setD(x)).catch(() => alive && setD(null));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return d;
}

function SampleNote({ s, what }: { s: Sample["tracking"]; what: string }) {
  return <span className="tk-sample"><b>Early sample</b>{what}: {s.map((g) => `${g.label}, ${g.periods}`).join(" · ")}</span>;
}

function HeatCourt({ off, def, color }: { off: Heat; def: Heat; color: string }) {
  const id = useId();
  const [side, setSide] = useState<"off" | "def">("off");
  const h = side === "off" ? off : def;
  const max = h ? Math.max(...h.flat()) : 1;
  return (
    <div className="tk-card">
      <div className="tk-row">
        <h4>Where on the court</h4>
        <Segmented options={[["off", "Offence"], ["def", "Defence"]]} value={side} onChange={setSide} />
      </div>
      {!h ? <div className="tk-empty">Less than 30 seconds seen on {side === "off" ? "offence" : "defence"}.</div> : (
        <Court height={270}>
          <filter id={id} x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur stdDeviation="0.45" /></filter>
          <g filter={`url(#${id})`}>
            {h.flatMap((c, x) => c.map((v, y) => (v > 0
              ? <rect key={`${x}-${y}`} x={x} y={y} width={1} height={1} fill={side === "off" ? color : "#2F6690"} opacity={Math.min(0.9, Math.sqrt(v / max) * 0.9)} /> : null)))}
          </g>
        </Court>)}
      <Caption>Attack to the right, own basket on the left.</Caption>
    </div>);
}

function Stack({ title, n, rows, unit }: { title: string; n: number; rows: Count[]; unit: string }) {
  const t = rows.reduce((s, r) => s + r.n, 0);
  return (
    <div className="tk-stack">
      <div className="tk-row"><b>{title}</b><span>{n} {unit}{n === 1 ? "" : "s"}</span></div>
      {t > 0 && <>
        <div className="tk-bar">{rows.map((r) => <i key={r.label} title={`${r.label}: ${r.n}`} style={{ flexGrow: r.n, background: COV[r.label] ?? "#BFB0B5" }} />)}</div>
        <div className="tk-legend">{rows.map((r) => <span key={r.label}><i style={{ background: COV[r.label] ?? "#BFB0B5" }} />{r.label} <b>{r.n}</b></span>)}</div>
      </>}
    </div>);
}

function ZoneBar({ z }: { z: Zones }) {
  return <div className="tk-bar">{ZONE.map(([k, l, c]) => <i key={k} title={`${l}: ${z[k].toFixed(1)}% of the time`} style={{ flexGrow: z[k], background: c }} />)}</div>;
}

function Gauge({ label, value, unit, r, hint }: { label: string; value: string; unit: string; r?: [number, number, number]; hint: string }) {
  const v = parseFloat(value), span = r ? r[1] - r[0] || 1 : 1;
  return (
    <div className="tk-g" title={hint}>
      <span>{label}</span><b>{value}<small>{unit}</small></b>
      {r && !Number.isNaN(v) && <>
        <div className="tk-range"><em style={{ left: `${((r[2] - r[0]) / span) * 100}%` }} /><i style={{ left: `${Math.min(100, Math.max(0, ((v - r[0]) / span) * 100))}%` }} /></div>
        <div className="tk-ends"><small>{r[0]}</small><small>avg {r[2]}</small><small>{r[1]}</small></div></>}
    </div>);
}

const profile = (p: { license: string | null }, comp: string) => (p.license ? `/player/${p.license}?comp=${encodeURIComponent(comp)}` : "#");

export function PlayerTracking({ comp, lic, color, name }: { comp: string; lic: string; color: string; name: string }) {
  const d = useData<PlayerT>("/api/analysis/tracking/player", { comp, lic });
  if (!d) return null;
  const s = d.screens;
  return (
    <>
      <Section title="Tracking" sub="own data from the broadcast video" />
      {d.enough && <>
        <SampleNote s={d.sample.tracking} what={`${clock(d.live_s)} of live play seen`} />
        <div className="tk-gs">
          <Gauge label="Distance" value={f0(d.m_per_min)} unit="m per live min" r={d.ref.m_per_min} hint="Metres per minute with the game clock running" />
          <Gauge label="Fast speed" value={f1(d.fast_kmh)} unit="km/h" r={d.ref.fast_kmh} hint="She is faster than this 5% of the time" />
          <Gauge label="Space on offence" value={f1(d.space_off_m)} unit="m" r={d.ref.space_off_m} hint="Median distance to the nearest defender" />
          <Gauge label="Tightness on defence" value={f1(d.gap_def_m)} unit="m" r={d.ref.gap_def_m} hint="Median distance to the nearest attacker (lower = closer)" />
        </div>
        <Caption>Scale: lowest, average and highest of the {d.ref_n} players tracked so far. Estimates from video, not official statistics.</Caption>
        <div className="tk-two">
          <HeatCourt off={d.heat_off} def={d.heat_def} color={color} />
          <div className="tk-card">
            <h4>Who she guards</h4>
            {d.matchups.length === 0 ? <div className="tk-empty">Not enough defensive time seen yet.</div> : d.matchups.map((m) => (
              <Link key={m.player_id} to={profile(m, comp)} className="tk-mu">
                <img src={m.photo} alt="" /><span>{m.name}</span>
                <div className="tk-mubar"><i style={{ width: `${m.share}%`, background: color }} /></div><b>{Math.round(m.share)}%</b>
              </Link>))}
            <Caption>Share of her half-court defence with each opponent as the nearest one. Help and switches count too.</Caption>
            {d.zones && <><h4 style={{ marginTop: 18 }}>Intensity</h4><ZoneBar z={d.zones} />
              <div className="tk-legend">{ZONE.map(([k, l, c]) => <span key={k}><i style={{ background: c }} />{l} <b>{Math.round(d.zones![k])}%</b></span>)}</div>
              <Caption>Share of live time. Walk under 7 km/h, jog 7–14, run 14–20, sprint over 20 (own thresholds).</Caption></>}
          </div>
        </div></>}
      {s && (s.handler + s.screener + s.on_ball_def + s.big_def > 0) && (
        <div className="tk-card" style={{ marginTop: 14 }}>
          <div className="tk-row"><h4>{name} in the pick-and-roll</h4>
            <SampleNote s={d.sample.screens} what="Labelled by hand" /></div>
          <div className="tk-pnr">
            {s.handler > 0 && <Stack title="As ball handler: coverage faced" n={s.handler} rows={s.handler_faced} unit="screen" />}
            {s.screener > 0 && <Stack title="As screener: what she does next" n={s.screener} rows={s.screener_action} unit="screen" />}
            {s.on_ball_def > 0 && <Stack title="Guarding the ball: how she gets past" n={s.on_ball_def} rows={s.on_ball_route} unit="screen" />}
            {s.big_def > 0 && <Stack title="Guarding the screener: coverage" n={s.big_def} rows={s.big_coverage} unit="screen" />}
          </div>
        </div>)}
    </>);
}

export function TeamTracking({ comp, team }: { comp: string; team: string }) {
  const d = useData<TeamT>("/api/analysis/tracking/team", { comp, team });
  if (d === undefined) return <div className="zb-loading">Loading…</div>;
  if (!d) return <div className="zb-loading">No tracked games of this team yet.</div>;
  const o = d.opp, s = d.screens;
  const rows: [string, N, N, string, string][] = [
    ["Area covered on offence", d.area_off, o?.area_off, "m²", "Area between the five attackers: bigger = more spacing"],
    ["Area covered on defence", d.area_def, o?.area_def, "m²", "Area between the five defenders: smaller = more compact"],
    ["Nearest defender on offence", d.gap_off, o?.gap_off, "m", "Median distance from an attacker to the nearest defender"],
    ["Distance per player", d.m_per_min, o?.m_per_min, "m / live min", "Average of the players on court, clock running"]];
  return (
    <>
      {d.live_s !== undefined && <>
        <SampleNote s={d.sample.tracking} what={`${clock(d.live_s)} of live play seen, ${d.named_share}% of positions with a name`} />
        <div className="tk-two">
          <div className="tk-card">
            <h4>Shape and movement</h4>
            <table className="tk-t"><thead><tr><th /><th>This team</th>{o && <th>{o.name}</th>}</tr></thead>
              <tbody>{rows.map(([l, a, b, u, h]) => <tr key={l} title={h}><td>{l}<small>{h}</small></td><td><b>{u === "m / live min" ? f0(a) : f1(a)}</b> {u}</td>
                {o && <td>{u === "m / live min" ? f0(b) : f1(b)} {u}</td>}</tr>)}</tbody></table>
            <Caption>Half-court play with all five players visible. Estimates from video, not official statistics.</Caption>
          </div>
          <HeatCourt off={d.heat_off} def={d.heat_def} color="#C8102E" />
        </div>
        <Section title="Players" sub="sorted by live time seen" />
        <div className="zb-table-wrap"><table className="zb-table tk-squad">
          <thead><tr><th className="tm">Player</th><th>Seen</th><th>m / min</th><th>Fast km/h</th><th>Space off (m)</th><th>Gap def (m)</th><th style={{ width: "18%" }}>Intensity</th><th className="tm">Guards most</th></tr></thead>
          <tbody>{d.squad.map((p) => <tr key={p.player_id}>
            <td className="tm"><Link to={profile(p, comp)}><img src={p.photo} alt="" />{p.name}</Link></td><td>{clock(p.live_s)}</td><td><b>{f0(p.m_per_min)}</b></td>
            <td>{f1(p.fast_kmh)}</td><td>{f1(p.space_off_m)}</td><td>{f1(p.gap_def_m)}</td><td>{p.zones && <ZoneBar z={p.zones} />}</td>
            <td className="tm">{p.top ? `${p.top.name} · ${Math.round(p.top.share)}%` : "–"}</td></tr>)}</tbody></table></div>
      </>}
      {s && <>
        <Section title="Pick-and-roll" sub={`${d.poss_watched ?? 0} offensive possessions watched`} />
        <SampleNote s={d.sample.screens} what="Labelled by hand" />
        <div className="tk-two">
          <div className="tk-card tk-pnr one"><h4>Defending it</h4>
            <Stack title="Coverage used" n={s.def_n} rows={s.def_used} unit="screen" />
            <Stack title="On-ball defender" n={s.def_n} rows={s.def_route} unit="screen" /></div>
          <div className="tk-card tk-pnr one"><h4>Attacking with it</h4>
            <Stack title="Coverage faced" n={s.off_n} rows={s.off_faced} unit="screen" />
            <Stack title="What the screener does" n={s.off_n} rows={s.off_action} unit="screen" />
            <div className="tk-hs">{s.handlers.map((h) => <Link key={h.player_id} to={profile(h, comp)}><img src={h.photo} alt="" /><span>{h.name}<small>{h.n} screens used</small></span></Link>)}</div></div>
        </div></>}
    </>);
}

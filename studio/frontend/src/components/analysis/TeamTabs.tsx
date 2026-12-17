// Analysis tabs of one team: profile, roster, game phases, shooting, lineups, game log.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import Plot from "../Plot";
import { getJSON, type Fig } from "../../analysisApi";
import { BAD, Caption, GOOD, MUTED, Section, Segmented, Tabs } from "./Widgets";

type Q = { comp: string; team: string; games: string };
type TabKey = "profile" | "roster" | "phases" | "shooting" | "lineups" | "games";

function useApi<T>(path: string, params: Record<string, string | undefined>) {
  const [data, setData] = useState<T | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const key = path + JSON.stringify(params);
  useEffect(() => {
    let alive = true;
    setErr(null);
    getJSON<T>(path, params).then((d) => alive && setData(d)).catch((e) => alive && setErr(String(e)));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return { data, err };
}

const Loading = ({ err }: { err?: string | null }) =>
  <div className="zb-loading">{err ? `Could not load: ${err}` : "Loading…"}</div>;

function Card({ children }: { children: React.ReactNode }) { return <div className="zb-chart">{children}</div>; }

// ---------------------------------------------------------------- profile
function Profile({ q }: { q: Q }) {
  const { data, err } = useApi<{ fig: Fig; note: string }>("/api/analysis/team/profile", { comp: q.comp, team: q.team });
  if (!data) return <Loading err={err} />;
  return <><Card><Plot fig={data.fig} /></Card><Caption>{data.note}</Caption></>;
}

// ---------------------------------------------------------------- roster
type RosterP = { license: string; name: string; number: string | null; photo: string; bio: string; poss: number;
  ortg: number | null; drtg: number | null; net: number | null };
function Roster({ q }: { q: Q }) {
  const { data, err } = useApi<{ players: RosterP[]; color: string; note: string }>("/api/analysis/team/roster", q);
  if (!data) return <Loading err={err} />;
  return (
    <>
      <div className="mx-grid">
        {data.players.map((p) => (
          <Link key={p.license} to={`/player/${p.license}?comp=${encodeURIComponent(q.comp)}&team=${encodeURIComponent(q.team)}`} className="mx-link"><div className="mx-card" style={{ ["--tc" as string]: data.color }}>
            <span className="net" style={{ color: p.net === null ? MUTED : p.net >= 0 ? GOOD : BAD }}>
              {p.net === null ? "–" : `${p.net > 0 ? "+" : ""}${p.net.toFixed(1)}`}</span>
            <img className="ph" src={p.photo} alt={p.name} />
            <div className="nm">{p.name}</div>
            <div className="no">{p.number ? `#${p.number}` : " "}</div>
            <div className="bi">{p.bio || " "}</div>
            <div className="st"><span><b>{p.poss}</b>poss</span><span><b>{p.ortg?.toFixed(0) ?? "–"}</b>ORtg</span>
              <span><b>{p.drtg?.toFixed(0) ?? "–"}</b>DRtg</span></div>
          </div></Link>
        ))}
      </div>
      <Caption>{data.note}</Caption>
    </>
  );
}

// ---------------------------------------------------------------- game phases
type PhaseRow = { phase: string; team_poss: number; team_share: number; team_PPP: number; league_PPP: number;
  PPP_diff: number; "team_eFG%": number; "team_TOV%": number };
type Ctx = { label: string; value: number; rank: number; vs_median: number; good_if_positive: boolean };
function Phases({ q }: { q: Q }) {
  const [side, setSide] = useState<"off" | "def">("off");
  const [detail, setDetail] = useState(false);
  const { data, err } = useApi<{ ppp: Fig; share: Fig; table: PhaseRow[]; context: Ctx[]; n_teams: number; note: string }>(
    "/api/analysis/team/phases", { ...q, side, detail: detail ? "1" : "0" });
  return (
    <>
      <div className="zb-toolbar">
        <Segmented options={[["off", "Offense"], ["def", "Defense (allowed)"]]} value={side} onChange={setSide} />
        <label className="zb-toggle"><input type="checkbox" checked={detail} onChange={(e) => setDetail(e.target.checked)} />
          Show sub-phases</label>
      </div>
      {!data ? <Loading err={err} /> : <>
        <div className="zb-two"><Card><Plot fig={data.ppp} /></Card><Card><Plot fig={data.share} /></Card></div>
        <div className="zb-table-wrap" style={{ marginTop: 12 }}>
          <table className="zb-table">
            <thead><tr><th className="tm">Phase</th><th>Poss</th><th>Share</th><th>PPP</th><th>League PPP</th>
              <th>vs league ({side === "def" ? "lower is better" : "higher is better"})</th><th>eFG%</th><th>TOV%</th></tr></thead>
            <tbody>{data.table.map((r) => {
              const good = side === "off" ? r.PPP_diff >= 0 : r.PPP_diff <= 0;
              return (
                <tr key={r.phase}><td className="tm">{r.phase}</td><td>{r.team_poss}</td>
                  <td>{(100 * r.team_share).toFixed(1)}%</td><td>{r.team_PPP?.toFixed(2)}</td><td>{r.league_PPP?.toFixed(2)}</td>
                  <td style={{ color: good ? GOOD : BAD, fontWeight: 600 }}>{r.PPP_diff > 0 ? "+" : ""}{r.PPP_diff?.toFixed(2)}</td>
                  <td>{(100 * r["team_eFG%"]).toFixed(1)}%</td><td>{(100 * r["team_TOV%"]).toFixed(1)}%</td></tr>);
            })}</tbody>
          </table>
        </div>
        <Caption>{data.note} Small samples (set pieces) with caution.</Caption>
        <Section title="Points by situation" sub="per game" />
        <div className="zb-ctx">
          {data.context.map((c) => {
            const good = c.good_if_positive ? c.vs_median >= 0 : c.vs_median <= 0;
            return (
              <div key={c.label} className="zb-oo">
                <span>{c.label} · #{c.rank}</span>
                <div className="zb-ctx-val">{c.value.toFixed(1)}</div>
                <em style={{ color: good ? GOOD : BAD }}>{c.vs_median > 0 ? "+" : ""}{c.vs_median.toFixed(1)} vs league median</em>
              </div>);
          })}
        </div>
        <Caption>#n = rank among the {data.n_teams} teams over the whole season; values use the selected games.</Caption>
      </>}
    </>
  );
}

// ---------------------------------------------------------------- shooting
type Shoot = { court: Fig; zones_fig: Fig; zones: string[]; players: { name: string; label: string; photo: string }[]; summary: string };
function Shooting({ q }: { q: Q }) {
  const [who, setWho] = useState<string[]>([]);
  const [zones, setZones] = useState<string[]>([]);
  const [result, setResult] = useState<"all" | "made" | "missed">("all");
  const { data, err } = useApi<Shoot>("/api/analysis/team/shooting",
    { ...q, players: who.join("|"), zones: zones.join("|"), result });
  const toggle = (list: string[], set: (v: string[]) => void, v: string) =>
    set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  return (
    <>
      {data && <div className="zb-filters">
        <div className="mx-strip">
          {data.players.map((p) => (
            <button key={p.name} className={`mx-chip ${who.includes(p.name) ? "on" : ""}`} onClick={() => toggle(who, setWho, p.name)}>
              <img src={p.photo} alt="" />{p.label}</button>))}
        </div>
        <div className="zb-toolbar">
          <div className="zb-pills">{data.zones.map((z) => (
            <button key={z} className={zones.includes(z) ? "on" : ""} onClick={() => toggle(zones, setZones, z)}>{z}</button>))}</div>
          <Segmented options={[["all", "All"], ["made", "Made"], ["missed", "Missed"]]} value={result} onChange={setResult} />
          {(who.length > 0 || zones.length > 0) && <button className="zb-btn" onClick={() => { setWho([]); setZones([]); }}>Clear filters</button>}
        </div>
      </div>}
      {!data ? <Loading err={err} /> : <>
        <div className="zb-two" style={{ gridTemplateColumns: "1fr 1.1fr" }}>
          <div><Card><Plot fig={data.court} /></Card><Caption>{data.summary}</Caption></div>
          <Card><Plot fig={data.zones_fig} /></Card>
        </div>
      </>}
    </>
  );
}

// ---------------------------------------------------------------- lineups
type Unit = { lineup: string; poss: number; ortg: number; drtg: number; net: number; players: { license: string; photo: string }[] };
type LuRow = { Lineup: string; poss: number; off_poss: number; def_poss: number; ORtg: number; DRtg: number; Net: number };
function Lineups({ q }: { q: Q }) {
  const [minPoss, setMinPoss] = useState(30);
  const [dragging, setDragging] = useState(30);
  const { data, err } = useApi<{ empty: boolean; fig?: Fig; best?: Unit[]; table?: LuRow[] }>(
    "/api/analysis/team/lineups", { ...q, min_poss: String(minPoss) });
  return (
    <>
      <div className="zb-toolbar">
        <label className="zb-range">Minimum possessions (offense + defense): <b>{dragging}</b>
          <input type="range" min={10} max={200} step={10} value={dragging}
            onChange={(e) => setDragging(+e.target.value)} onMouseUp={() => setMinPoss(dragging)}
            onTouchEnd={() => setMinPoss(dragging)} onKeyUp={() => setMinPoss(dragging)} /></label>
      </div>
      {!data ? <Loading err={err} /> : data.empty ? <div className="zb-loading">No lineup reaches that number of possessions in the selected games.</div> : <>
        <Card><Plot fig={data.fig} /></Card>
        <Section title="Best units" sub="top 3 by net rating" />
        {data.best!.map((u) => (
          <div key={u.lineup} className="mx-unit">
            <div className="faces">{u.players.map((p) => <Link key={p.license} to={`/player/${p.license}?comp=${encodeURIComponent(q.comp)}&team=${encodeURIComponent(q.team)}`}><img src={p.photo} alt="" /></Link>)}</div>
            <div className="txt">{u.lineup}<br /><span style={{ color: "#6B7280" }}>{u.poss} poss · ORtg {u.ortg.toFixed(1)} · DRtg {u.drtg.toFixed(1)}</span></div>
            <div className="net" style={{ color: u.net >= 0 ? "#047857" : "#B91C1C" }}>{u.net > 0 ? "+" : ""}{u.net.toFixed(1)}</div>
          </div>))}
        <div className="zb-table-wrap">
          <table className="zb-table"><thead><tr><th className="tm">Lineup</th><th>Poss</th><th>Off poss</th><th>Def poss</th><th>ORtg</th><th>DRtg</th><th>Net</th></tr></thead>
            <tbody>{data.table!.map((r) => (
              <tr key={r.Lineup}><td className="tm" style={{ maxWidth: 520 }}>{r.Lineup}</td><td>{r.poss}</td><td>{r.off_poss}</td><td>{r.def_poss}</td>
                <td>{r.ORtg.toFixed(1)}</td><td>{r.DRtg.toFixed(1)}</td>
                <td style={{ color: r.Net >= 0 ? GOOD : BAD, fontWeight: 600 }}>{r.Net > 0 ? "+" : ""}{r.Net.toFixed(1)}</td></tr>))}</tbody></table>
        </div>
        <Caption>Small samples: treat units under ~100 possessions with caution.</Caption>
      </>}
    </>
  );
}

// ---------------------------------------------------------------- game log
type GameRow = { game_id: string; round: string; home: boolean; opp: string; crest: string; win: boolean; pts: number;
  opp_pts: number; label: string; poss: number; ortg: number; drtg: number; net: number; efg: number; tov: number; orb: number; ftr: number };
function GameLog({ q }: { q: Q }) {
  const { data, err } = useApi<{ fig: Fig; games: GameRow[] }>("/api/analysis/team/gamelog", q);
  if (!data) return <Loading err={err} />;
  return (
    <>
      <div className="mx-games">
        {data.games.map((g) => (
          <div key={g.game_id} className="mx-game" style={{ ["--rc" as string]: g.win ? GOOD : "#DC2626" }}>
            R{g.round} · {g.home ? "vs" : "@"}<br /><img src={g.crest} alt="" />
            <div className="on">{g.opp}</div><div className="sc">{g.win ? "W" : "L"} {g.pts}-{g.opp_pts}</div>
          </div>))}
      </div>
      <Card><Plot fig={data.fig} /></Card>
      <div className="zb-table-wrap" style={{ marginTop: 12 }}>
        <table className="zb-table"><thead><tr><th className="tm">Game</th><th>Poss</th><th>ORtg</th><th>DRtg</th><th>Net</th>
          <th>eFG%</th><th>TOV%</th><th>ORB%</th><th>FT rate</th></tr></thead>
          <tbody>{data.games.map((g) => (
            <tr key={g.game_id}><td className="tm" style={{ maxWidth: 360 }}>{g.label}</td><td>{g.poss}</td><td>{g.ortg.toFixed(1)}</td>
              <td>{g.drtg.toFixed(1)}</td><td style={{ color: g.net >= 0 ? GOOD : BAD, fontWeight: 600 }}>{g.net > 0 ? "+" : ""}{g.net.toFixed(1)}</td>
              <td>{g.efg.toFixed(1)}%</td><td>{g.tov.toFixed(1)}%</td><td>{g.orb.toFixed(1)}%</td><td>{g.ftr.toFixed(3)}</td></tr>))}</tbody></table>
      </div>
    </>
  );
}

export default function TeamTabs({ q }: { q: Q }) {
  const [tab, setTab] = useState<TabKey>("profile");
  return (
    <>
      <Tabs<TabKey> value={tab} onChange={setTab} tabs={[["profile", "Profile"], ["roster", "Roster"], ["phases", "Game phases"],
        ["shooting", "Shooting"], ["lineups", "Lineups"], ["games", "Game log"]]} />
      <div className="zb-tabpanel">
        {tab === "profile" && <Profile q={q} />}
        {tab === "roster" && <Roster q={q} />}
        {tab === "phases" && <Phases q={q} />}
        {tab === "shooting" && <Shooting q={q} />}
        {tab === "lineups" && <Lineups q={q} />}
        {tab === "games" && <GameLog q={q} />}
      </div>
    </>
  );
}

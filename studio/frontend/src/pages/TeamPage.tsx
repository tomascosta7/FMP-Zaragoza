// Analysis area: Casademont Zaragoza home (next match + standings) and Competitors (scouting).
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { getJSON, type Home, type Meta, type TeamHeader } from "../analysisApi";
import TeamTabs from "../components/analysis/TeamTabs";
import { Banner, Caption, KpiCards, MatchHero, PlayerCards, Section, Segmented, Standings, Upcoming, type CardPlayer } from "../components/analysis/Widgets";

export const COMPS = ["LF Endesa", "EuroLeague Women"];

export function useComp(): [string, (c: string) => void] {
  const [sp, setSp] = useSearchParams();
  const comp = COMPS.includes(sp.get("comp") ?? "") ? sp.get("comp")! : "LF Endesa";
  return [comp, (c) => { const n = new URLSearchParams(sp); n.set("comp", c); setSp(n); }];
}

function GamesFilter({ games, value, onChange }: { games: TeamHeader["games"]; value: string; onChange: (v: string) => void }) {
  const mode = value === "all" ? "all" : value === "last5" ? "last5" : "custom";
  const picked = mode === "custom" ? new Set(value.split(",").filter(Boolean)) : new Set(games.map((g) => g.game_id));
  const [open, setOpen] = useState(false);
  const n = mode === "all" ? games.length : mode === "last5" ? Math.min(5, games.length) : picked.size;
  return (
    <div className="zb-gfilter">
      <span className="zb-glabel">Games</span>
      <Segmented options={[["all", "All"], ["last5", "Last 5"], ["custom", "Custom"]]} value={mode}
        onChange={(m) => { if (m === "custom") { onChange(games.map((g) => g.game_id).join(",")); setOpen(true); } else { onChange(m); setOpen(false); } }} />
      <span className="zb-gcount">{n} of {games.length} games</span>
      {mode === "custom" && <button className="zb-btn" onClick={() => setOpen(!open)}>{open ? "Close" : "Choose games"}</button>}
      {mode === "custom" && open && (
        <div className="zb-gpop">
          {games.map((g) => (
            <label key={g.game_id}><input type="checkbox" checked={picked.has(g.game_id)} onChange={() => {
              const s = new Set(picked); if (s.has(g.game_id)) { s.delete(g.game_id); } else { s.add(g.game_id); }
              onChange(games.filter((x) => s.has(x.game_id)).map((x) => x.game_id).join(",") || "none");
            }} />{g.label}</label>))}
        </div>)}
    </div>
  );
}

export default function TeamPage({ mode }: { mode: "home" | "competitors" }) {
  const [comp, setComp] = useComp();
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const [meta, setMeta] = useState<Meta | null>(null);
  const [head, setHead] = useState<TeamHeader | null>(null);
  const [home, setHome] = useState<Home | null>(null);
  const [games, setGames] = useState("all");
  const [phase, setPhase] = useState<string | undefined>(undefined);
  const [roster, setRoster] = useState<{ players: CardPlayer[]; color: string } | null>(null);
  const [allPlayers, setAllPlayers] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => { getJSON<Meta>("/api/analysis/meta").then(setMeta).catch((e) => setErr(String(e))); }, []);
  const teams = useMemo(() => meta?.competitions.find((c) => c.name === comp)?.teams.filter((t) => t.team !== meta.default_team) ?? [], [meta, comp]);
  const team = mode === "home" ? (meta?.default_team ?? "CASADEMONT ZARAGOZA")
    : (teams.find((t) => t.team === sp.get("team"))?.team ?? teams[0]?.team);

  useEffect(() => { setGames("all"); }, [comp, team]);
  useEffect(() => {
    if (!team) return;
    setHead(null);
    getJSON<TeamHeader>("/api/analysis/team", { comp, team }).then(setHead).catch((e) => setErr(String(e)));
  }, [comp, team]);
  useEffect(() => { setPhase(undefined); setHome(null); }, [comp]);
  useEffect(() => {
    if (mode !== "home") return;
    getJSON<Home>("/api/analysis/home", { comp, phase }).then(setHome).catch((e) => setErr(String(e)));
  }, [comp, mode, phase]);

  useEffect(() => {
    if (!team) return;
    setRoster(null); setAllPlayers(false);
    getJSON<{ players: CardPlayer[]; color: string }>("/api/analysis/team/roster", { comp, team }).then(setRoster).catch(() => {});
  }, [comp, team]);

  const scout = (opp: string) => nav(`/competitors?comp=${encodeURIComponent(comp)}&team=${encodeURIComponent(opp)}`);
  const pickTeam = (t: string) => { const n = new URLSearchParams(sp); n.set("team", t); setSp(n); };

  return (
    <div className="zb-page">
      <div className="zb-pagebar">
        <Segmented options={COMPS.map((c) => [c, c] as [string, string])} value={comp} onChange={setComp} />
        {mode === "competitors" && teams.length > 0 && (
          <div className="zb-teampick">
            {team && <img src={teams.find((t) => t.team === team)?.crest} alt="" />}
            <select value={team} onChange={(e) => pickTeam(e.target.value)}>
              {teams.map((t) => <option key={t.team} value={t.team}>{t.name}</option>)}
            </select>
          </div>)}
        {head && <GamesFilter games={head.games} value={games} onChange={setGames} />}
      </div>
      {err && <div className="zb-loading">Could not load: {err}</div>}
      {!head ? <div className="zb-loading">Loading…</div> : <>
        <Banner h={head} />

        {mode === "home" && home && home.next.length > 0 && (
          <MatchHero g={home.next[0]} team={head.name} teamCrest={head.crest} comp={comp}
            record={head.chips.filter((c) => c.label === "Record" || c.label === "Position").map((c) => `${c.label} ${c.value}`).join(" · ")}
            onScout={() => scout(home.next[0].opp)} />)}

        <KpiCards kpis={head.kpis} n={head.n_teams} />
        <Caption>Season values · rank among the {head.n_teams} {comp} teams · line = 3-game rolling trend</Caption>

        {roster && roster.players.length > 0 && <>
          <Section title={mode === "home" ? "The roster" : "Key players"} sub="Top scorers · per game this season · click a player for her full profile"
            right={roster.players.length > 5 && <button className="zb-link" onClick={() => setAllPlayers(!allPlayers)}>
              {allPlayers ? "Show top 5" : `All ${roster.players.length} players →`}</button>} />
          <PlayerCards players={[...roster.players].sort((a, b) => (b.pts ?? 0) - (a.pts ?? 0)).slice(0, allPlayers ? undefined : 5)} color={roster.color}
            href={(p) => `/player/${p.license}?comp=${encodeURIComponent(comp)}&team=${encodeURIComponent(head.team)}`} />
        </>}

        {mode === "home" && home && (
          <div className="zb-homegrid">
            <div>
              <Section title="Standings" sub={home.standings_title} />
              {home.phases.length > 1 && (
                <Segmented options={home.phases.map((p) => [p.key, p.label] as [string, string])}
                  value={home.phase ?? home.phases[0].key} onChange={setPhase} />)}
              <Standings rows={home.standings} />
              <Caption>Computed from the play-by-play data (wins, then point differential); official tie-breakers not applied.</Caption>
            </div>
            <div>
              <Section title="Coming up" />
              {home.next.length === 0
                ? <div className="zb-loading">No games scheduled yet in the {comp} calendar.</div>
                : <Upcoming games={home.next.slice(home.next.length > 1 ? 1 : 0)} onScout={scout} />}
            </div>
          </div>)}

        {mode === "competitors" && <ScoutingNote />}

        <Section title="Team analysis" sub="Filter the games in the bar above" />
        <TeamTabs q={{ comp, team: head.team, games }} />
      </>}
    </div>
  );
}

function ScoutingNote() {
  return null;
}

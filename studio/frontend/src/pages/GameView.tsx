import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import {
  api, fmtClock, fmtVideo, type GameDetail, type GameEvent, type Possession, type TrackFrame, type TrackPlayer,
  teamShort, ZARAGOZA_ID,
} from "../api";
import { Court, CourtText } from "../components/Court";
import { Crest } from "../components/Crest";

const OPP = "#1f3a5f";
const RED = "#c8102e";
const REF = "#9a9a9a";

const GROUPS: Record<string, string[]> = {
  Shots: ["2pt", "3pt", "freethrow"],
  Rebounds: ["rebound"],
  Turnovers: ["turnover", "steal"],
  Fouls: ["foul"],
  Assists: ["assist", "block"],
  Other: ["substitution", "timeout", "period"],
};
const TAG: Record<string, string> = {
  "2pt": "#2b6cb0", "3pt": "#6b46c1", freethrow: "#319795", rebound: "#718096", turnover: "#c05621",
  steal: "#2f855a", foul: "#b7791f", assist: "#d53f8c", block: "#2c7a7b", substitution: "#a0aec0",
  timeout: "#4a5568", period: "#1a202c",
};

function colourOf(p: TrackPlayer): string {
  if (p.role === "referee" || p.team_id == null) return REF;
  return p.team_id === ZARAGOZA_ID ? RED : OPP;
}

/** Index of the last element with key <= value (binary search), -1 if none. */
function lastAtOrBefore<T>(arr: T[], value: number, key: (t: T) => number): number {
  let lo = 0, hi = arr.length - 1, ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (key(arr[mid]) <= value) { ans = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return ans;
}

function spread(ps: TrackPlayer[]): number | null {
  if (ps.length < 3) return null;
  const cx = ps.reduce((s, p) => s + p.x, 0) / ps.length;
  const cy = ps.reduce((s, p) => s + p.y, 0) / ps.length;
  return ps.reduce((s, p) => s + Math.hypot(p.x - cx, p.y - cy), 0) / ps.length;
}

export default function GameView() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const startAt = params.get("t") ? Number(params.get("t")) : null;   // ?t=<video ms> opens the game there
  const [detail, setDetail] = useState<GameDetail | null>(null);
  const [events, setEvents] = useState<GameEvent[]>([]);
  const [poss, setPoss] = useState<Possession[]>([]);
  const [frames, setFrames] = useState<TrackFrame[]>([]);
  const [nowMs, setNowMs] = useState(0);
  const [layer, setLayer] = useState<"live" | "shots">("live");
  const [groups, setGroups] = useState<string[]>(["Shots", "Turnovers", "Fouls"]);
  const videoRef = useRef<HTMLVideoElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.game(id).then(async (d) => {
      setDetail(d);
      const all: TrackFrame[] = [];
      for (const w of d.tracking_windows) all.push(...(await api.tracking(id, w.start_video_ms, w.end_video_ms)));
      setFrames(all.sort((a, b) => a.t - b.t));
      const first = startAt ?? (d.tracking_windows.length ? d.tracking_windows[0].start_video_ms : null);
      if (first != null) {
        setNowMs(first);
        if (videoRef.current) videoRef.current.currentTime = first / 1000;
      }
    });
    api.events(id).then(setEvents);
    api.possessions(id).then(setPoss);
  }, [id]);

  // Follow the video smoothly (requestAnimationFrame instead of the 4 Hz timeupdate).
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      const v = videoRef.current;
      if (v && v.readyState > 0) setNowMs(v.currentTime * 1000);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);

  const synced = useMemo(() => events.filter((e) => e.video_time_ms != null)
    .sort((a, b) => a.video_time_ms! - b.video_time_ms!), [events]);
  const curEventIdx = lastAtOrBefore(synced, nowMs, (e) => e.video_time_ms!);
  const curEvent = curEventIdx >= 0 ? synced[curEventIdx] : null;

  // Interpolated player positions at the current video time.
  const live = useMemo(() => {
    const i = lastAtOrBefore(frames, nowMs, (f) => f.t);
    if (i < 0) return null;
    const a = frames[i];
    const b = frames[i + 1];
    if (nowMs - a.t > 400 && (!b || b.t - nowMs > 400)) return null;
    if (!b || b.t - a.t > 600) return { frame: a, players: a.players };
    const w = (nowMs - a.t) / (b.t - a.t);
    const nb = new Map(b.players.map((p) => [p.track_id, p]));
    const players = a.players.map((p) => {
      const q = nb.get(p.track_id);
      return q ? { ...p, x: p.x + (q.x - p.x) * w, y: p.y + (q.y - p.y) * w } : p;
    });
    return { frame: a, players };
  }, [frames, nowMs]);

  const filtered = useMemo(() => {
    const types = new Set(groups.flatMap((g) => GROUPS[g]));
    return synced.filter((e) => types.has(e.event_type));
  }, [synced, groups]);

  useEffect(() => {   // keep the current event visible in the list
    const el = listRef.current?.querySelector(".ev.current");
    if (el) el.scrollIntoView({ block: "nearest" });
  }, [curEvent?.event_id]);

  const seek = (ms: number | null, lead = 4000) => {
    if (ms == null || !videoRef.current) return;
    videoRef.current.currentTime = Math.max(0, (ms - lead) / 1000);
    videoRef.current.play().catch(() => {});
  };

  if (!detail) return <div className="empty">Loading…</div>;
  const g = detail.game;
  const names = new Map(detail.roster.map((r) => [r.player_id, `${r.jersey} ${r.player_name}`]));
  const clock = live?.frame.clock_s ?? null;
  const period = live?.frame.period ?? curEvent?.period ?? 1;
  const shots = synced.filter((e) => ["2pt", "3pt"].includes(e.event_type) && e.x != null);

  // Possession timeline over the synced video range.
  const t0 = Math.min(...poss.filter((p) => p.start_video_ms != null).map((p) => p.start_video_ms!));
  const t1 = Math.max(...poss.filter((p) => p.end_video_ms != null).map((p) => p.end_video_ms!));
  const pct = (ms: number) => `${((ms - t0) / (t1 - t0)) * 100}%`;

  const zgz = live?.players.filter((p) => p.team_id === ZARAGOZA_ID && p.role !== "referee") ?? [];
  const opp = live?.players.filter((p) => p.team_id != null && p.team_id !== ZARAGOZA_ID && p.role !== "referee") ?? [];
  const fastest = live ? Math.max(0, ...live.players.map((p) => p.speed ?? 0)) : 0;

  return (
    <>
      <div className="row">
        <Link to="/studio" className="sub" style={{ margin: 0 }}>← Games</Link>
        <span className="sub" style={{ margin: 0, display: "flex", alignItems: "center", gap: 8 }}>
          <img src={`/api/competitions/${encodeURIComponent(g.competition)}/logo`} alt="" height={26} style={{ borderRadius: 4 }}
            onError={(e) => ((e.target as HTMLImageElement).style.display = "none")} />
          {g.competition} · {g.date} · {g.venue}</span>
      </div>
      <div className="game-head">
        <Crest teamId={g.home_team_id} name={g.home_team} size={54} />
        <div>
          <h1 style={{ margin: 0 }}>{teamShort(g.home_team)} <span className="score">{g.home_score}–{g.away_score}</span> {teamShort(g.away_team)}</h1>
          <div className="chips">
            <span className="chip red">{detail.video?.source ?? "No video"}</span>
            <span className="chip ok">{detail.row_counts.video_anchors ?? 0} clock anchors</span>
            <span className="chip">{detail.row_counts.player_tracking ?? 0} player positions</span>
          </div>
        </div>
        <Crest teamId={g.away_team_id} name={g.away_team} size={54} />
        <div style={{ marginLeft: "auto" }}>
          <div style={{ display: "flex", gap: 8 }}>
            <Link className="btn ghost" to={`/label/${id}`}>Label frames</Link>
            <Link className="btn ghost" to={`/label/${id}?set=eval`}>Evaluation frames</Link>
            <Link className="btn ghost" to={`/calibrate/${id}`}>Calibrate court</Link>
            <Link className="btn ghost" to={`/process/${id}`}>Process tracking</Link>
            <Link className="btn ghost" to={`/review/${id}`}>Review players</Link>
            <Link className="btn" to={`/analytics/${id}`}>Analytics</Link>
          </div>
        </div>
      </div>

      <div className="layout">
        <div>
          <div className="card">
            {detail.video ? <video ref={videoRef} src={api.videoUrl(id)} controls preload="metadata" />
              : <div className="empty">No video registered for this game.</div>}
            <div className="scoreline">
              <span>{teamShort(g.home_team)} {curEvent?.score_home ?? 0} – {curEvent?.score_away ?? 0} {teamShort(g.away_team)}</span>
              <span className="clock">Q{period} {clock != null ? fmtClock(clock) : curEvent?.game_clock ?? "--:--"}</span>
              <span className="sub" style={{ margin: 0 }}>video {fmtVideo(nowMs)}</span>
              {live ? <span className="chip ok">Tracking on</span> : <span className="chip">No tracking here</span>}
            </div>
            <div className="timeline" onClick={(e) => {
              const r = (e.currentTarget as HTMLDivElement).getBoundingClientRect();
              seek(t0 + ((e.clientX - r.left) / r.width) * (t1 - t0), 0);
            }}>
              {poss.filter((p) => p.start_video_ms != null && p.end_video_ms != null).map((p) => (
                <div key={p.possession_id} className="poss" title={`${teamShort(p.team)} · ${p.outcome} · ${p.points} pts`}
                  style={{ left: pct(p.start_video_ms!), width: `calc(${pct(p.end_video_ms!)} - ${pct(p.start_video_ms!)})`,
                    background: p.team_id === ZARAGOZA_ID ? RED : OPP, opacity: p.points > 0 ? 0.95 : 0.35 }} />
              ))}
              {detail.tracking_windows.map((w) => (
                <div key={w.start_video_ms} className="tracked" title="Tracked window"
                  style={{ left: pct(w.start_video_ms), width: `calc(${pct(w.end_video_ms)} - ${pct(w.start_video_ms)})` }} />
              ))}
              {nowMs >= t0 && nowMs <= t1 && <div className="now" style={{ left: pct(nowMs) }} />}
            </div>
            <div className="tl-labels"><span>Possessions (dark = scored)</span><span><span className="dot" style={{ background: "var(--ok)" }} />tracked</span></div>
          </div>

          <div className="card" style={{ marginTop: 16 }}>
            <div className="row">
              <h2 style={{ margin: 0 }}>2D court</h2>
              <div className="toggle">
                <button className={layer === "live" ? "on" : ""} onClick={() => setLayer("live")}>Live tracking</button>
                <button className={layer === "shots" ? "on" : ""} onClick={() => setLayer("shots")}>Shot chart</button>
              </div>
            </div>
            <Court height={340}>
              {layer === "live" && live?.players.map((p) => (
                <g key={p.track_id}>
                  <circle cx={p.x} cy={p.y} r={0.42} fill={colourOf(p)} stroke="#fff" strokeWidth={0.08} />
                  <CourtText x={p.x} y={p.y} size={0.36} color="#fff">{p.jersey ?? (p.role === "referee" ? "R" : "?")}</CourtText>
                </g>
              ))}
              {layer === "shots" && shots.map((s) => {
                const c = s.team_id === ZARAGOZA_ID ? RED : OPP;
                return s.made
                  ? <circle key={s.event_id} cx={s.x!} cy={s.y!} r={0.28} fill={c} opacity={0.85} onClick={() => seek(s.video_time_ms)} style={{ cursor: "pointer" }} />
                  : <g key={s.event_id} onClick={() => seek(s.video_time_ms)} style={{ cursor: "pointer" }} stroke={c} strokeWidth={0.09} opacity={0.75}>
                      <line x1={s.x! - 0.22} y1={s.y! - 0.22} x2={s.x! + 0.22} y2={s.y! + 0.22} />
                      <line x1={s.x! - 0.22} y1={s.y! + 0.22} x2={s.x! + 0.22} y2={s.y! - 0.22} />
                    </g>;
              })}
              {layer === "live" && !live && <CourtText x={14} y={7.5} size={0.7} color="#9a8f84">No tracking at this moment of the video</CourtText>}
            </Court>
            <div className="legend" style={{ marginTop: 8 }}>
              <span><span className="dot" style={{ background: RED }} />{teamShort(g.home_team_id === ZARAGOZA_ID ? g.home_team : g.away_team)}</span>
              <span><span className="dot" style={{ background: OPP }} />{teamShort(g.home_team_id === ZARAGOZA_ID ? g.away_team : g.home_team)}</span>
              <span><span className="dot" style={{ background: REF }} />Referees</span>
              {layer === "shots" && <span>● made · ✕ missed · click a shot to watch it</span>}
            </div>
            {layer === "live" && (
              <div className="kpis">
                <div className="kpi"><b>{live ? live.players.filter((p) => p.role !== "referee").length : "–"}</b><span>players tracked</span></div>
                <div className="kpi"><b>{spread(zgz)?.toFixed(1) ?? "–"} m</b><span>Zaragoza spacing</span></div>
                <div className="kpi"><b>{spread(opp)?.toFixed(1) ?? "–"} m</b><span>Opponent spacing</span></div>
                <div className="kpi"><b>{live ? (fastest * 3.6).toFixed(1) : "–"} km/h</b><span>Top speed now</span></div>
              </div>
            )}
          </div>
        </div>

        <div className="card">
          <h2>Play-by-play</h2>
          <div className="filters">
            {Object.keys(GROUPS).map((k) => (
              <button key={k} className={groups.includes(k) ? "on" : ""}
                onClick={() => setGroups((gs) => gs.includes(k) ? gs.filter((x) => x !== k) : [...gs, k])}>{k}</button>
            ))}
          </div>
          <div className="events" ref={listRef}>
            {filtered.map((e) => (
              <div key={e.event_id} className={`ev ${curEvent?.event_id === e.event_id ? "current" : ""}`} onClick={() => seek(e.video_time_ms)}>
                <span className="q">Q{e.period} {e.game_clock}</span>
                <span><span className="tag" style={{ background: TAG[e.event_type] ?? "#888" }}>{e.event_type}</span></span>
                <span>
                  <b style={{ color: e.team_id === ZARAGOZA_ID ? RED : OPP }}>{e.player_id ? names.get(e.player_id) ?? "" : e.team ? teamShort(e.team) : ""}</b>{" "}
                  {e.subtype}{e.made === true ? " ✓" : ""}
                  <span className="q"> · {e.score_home}–{e.score_away}</span>
                </span>
              </div>
            ))}
          </div>
          <p className="sub" style={{ marginTop: 10, marginBottom: 0 }}>Click any action to jump to it in the video (4 s before).</p>
        </div>
      </div>
    </>
  );
}

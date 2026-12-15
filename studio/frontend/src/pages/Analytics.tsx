import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, fmtVideo, type GameDetail, teamShort, ZARAGOZA_ID } from "../api";
import { Court, CourtText } from "../components/Court";

type Zone = { seconds: number; metres: number };
type Row = {
  player_id?: number; group?: number; player_name?: string; jersey?: string; team_id: number | null;
  tracked_s: number; distance_m: number; m_per_min: number | null; peak_speed_kmh: number | null;
  zones: Record<string, Zone>; heatmap: number[][];
};
type Spacing = { possession_id: string; team_id: number; period: number; start_video_ms: number; outcome: string;
  points: number; frames: number; spread_m: number; hull_m2: number | null };
type Res = { players: Row[]; unidentified: Row[]; spacing: Spacing[];
  coverage: { tracked_frames?: number; tracked_seconds?: number; identified_share?: number };
  zones_definition: Record<string, [number, number]> };

const ZC: Record<string, string> = { walk: "#d9d4cc", jog: "#9fc5e8", run: "#f6b26b", sprint: "#c8102e" };

export default function Analytics() {
  const { id = "" } = useParams();
  const [res, setRes] = useState<Res | null>(null);
  const [detail, setDetail] = useState<GameDetail | null>(null);
  const [sel, setSel] = useState<string | null>(null);

  useEffect(() => {
    fetch(`/api/games/${id}/analytics`).then((r) => r.json()).then(setRes);
    api.game(id).then(setDetail);
  }, [id]);

  const rows = useMemo(() => {
    if (!res) return [];
    const named = res.players.map((p) => ({ ...p, key: `p${p.player_id}`, label: `#${p.jersey ?? "?"} ${p.player_name ?? p.player_id}` }));
    const groups = res.unidentified.map((g) => ({ ...g, key: `g${g.group}`, label: "Unidentified players" }));
    return [...named, ...groups].sort((a, b) => (a.team_id === ZARAGOZA_ID ? 0 : 1) - (b.team_id === ZARAGOZA_ID ? 0 : 1) || b.tracked_s - a.tracked_s);
  }, [res]);
  const selected = rows.find((r) => r.key === sel) ?? rows[0];
  const teamName = (t: number | null) => {
    if (!detail || t == null) return "";
    return teamShort(t === detail.game.home_team_id ? detail.game.home_team : detail.game.away_team);
  };

  if (!res || !detail) return <div className="empty">Computing…</div>;
  const maxHeat = selected ? Math.max(...selected.heatmap.flat(), 1e-9) : 1;
  const sp = res.spacing;
  const avg = (t: (s: Spacing) => boolean) => {
    const v = sp.filter(t).map((s) => s.spread_m);
    return v.length ? (v.reduce((a, b) => a + b, 0) / v.length).toFixed(2) : "–";
  };

  return (
    <>
      <div className="row">
        <Link to={`/games/${id}`} className="sub" style={{ margin: 0 }}>← Game</Link>
        <Link to={`/review/${id}`} className="btn ghost">Review players</Link>
      </div>
      <h1>Analytics · tracking</h1>
      <p className="sub">Physical and spatial metrics reconstructed from the broadcast tracking. Research values, not official statistics.</p>
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="kpis" style={{ marginTop: 0 }}>
          <div className="kpi"><b>{res.coverage.tracked_seconds ?? 0} s</b><span>video with tracking</span></div>
          <div className="kpi"><b>{Math.round((res.coverage.identified_share ?? 0) * 100)}%</b><span>positions with a name</span></div>
          <div className="kpi"><b>{res.players.length}</b><span>players identified</span></div>
          <div className="kpi"><b>{sp.length}</b><span>possessions with spacing</span></div>
        </div>
        {(res.coverage.tracked_seconds ?? 0) < 600 && <p className="sub" style={{ margin: "10px 0 0" }}>
          ⚠ Only {res.coverage.tracked_seconds} s of the game are tracked: these numbers show how the metrics work, not how the game was.
          Process full quarters and assign players in Review to make them meaningful.</p>}
      </div>
      <div className="layout">
        <div className="card">
          <h2>Players</h2>
          <table>
            <thead><tr><th>Player</th><th>Team</th><th>Tracked</th><th>Distance</th><th>m/min</th><th>Peak km/h</th><th style={{ width: 160 }}>Speed zones (time)</th></tr></thead>
            <tbody>
              {rows.map((r) => {
                const tot = Object.values(r.zones).reduce((s, z) => s + z.seconds, 0) || 1;
                return (
                  <tr key={r.key} onClick={() => setSel(r.key)} style={{ cursor: "pointer", background: selected?.key === r.key ? "#fbe9ec" : undefined }}>
                    <td><b style={{ color: r.team_id === ZARAGOZA_ID ? "var(--red)" : "var(--navy)" }}>{r.label}</b></td>
                    <td>{teamName(r.team_id)}</td>
                    <td>{r.tracked_s} s</td>
                    <td>{r.distance_m} m</td>
                    <td>{r.m_per_min ?? "–"}</td>
                    <td>{r.peak_speed_kmh ?? "–"}</td>
                    <td>
                      <div style={{ display: "flex", height: 12, borderRadius: 6, overflow: "hidden" }}>
                        {Object.entries(r.zones).map(([k, z]) => <div key={k} title={`${k}: ${z.seconds} s · ${z.metres} m`}
                          style={{ width: `${(z.seconds / tot) * 100}%`, background: ZC[k] }} />)}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <div className="legend" style={{ marginTop: 10 }}>
            {Object.entries(res.zones_definition).map(([k, [lo, hi]]) => (
              <span key={k}><span className="dot" style={{ background: ZC[k] }} />{k} {hi >= 99 ? `> ${lo}` : `${lo}–${hi}`} m/s</span>
            ))}
            <span>· peak = 95th percentile of the smoothed speed</span>
          </div>
        </div>
        <div className="card">
          <h2>Heatmap · {selected?.label} ({teamName(selected?.team_id ?? null)})</h2>
          <Court height={250}>
            {selected?.heatmap.map((col, i) => col.map((v, j) => v > 0 && (
              <rect key={`${i}-${j}`} x={i} y={j} width={1} height={1} fill={selected.team_id === ZARAGOZA_ID ? "#c8102e" : "#1f3a5f"}
                opacity={Math.min(0.9, 0.08 + (v / maxHeat) * 0.85)} />
            )))}
            <CourtText x={25} y={14.2} size={0.6} color="#7c6f62">attack →</CourtText>
          </Court>
          <p className="sub" style={{ fontSize: 12, margin: "8px 0 0" }}>Time spent in each 1 × 1 m cell, always drawn attacking to the right (direction from the official shots of each period).</p>
        </div>
      </div>
      <div className="card" style={{ marginTop: 16 }}>
        <div className="row">
          <h2 style={{ margin: 0 }}>Offensive spacing per possession</h2>
          <span className="sub" style={{ margin: 0 }}>average spread: {teamShort(detail.game.home_team)} {avg((s) => s.team_id === detail.game.home_team_id)} m ·
            {" "}{teamShort(detail.game.away_team)} {avg((s) => s.team_id === detail.game.away_team_id)} m</span>
        </div>
        {sp.length === 0 ? <p className="sub">No possession has enough tracked frames yet.</p> : (
          <svg viewBox={`0 0 ${Math.max(300, sp.length * 34)} 170`} style={{ width: "100%", height: 190 }}>
            {sp.map((s, i) => {
              const h = (s.spread_m / 8) * 130;
              return (
                <g key={s.possession_id}>
                  <rect x={i * 34 + 6} y={140 - h} width={22} height={h} rx={3}
                    fill={s.team_id === ZARAGOZA_ID ? "#c8102e" : "#1f3a5f"} opacity={s.points > 0 ? 1 : 0.5}>
                    <title>{`${fmtVideo(s.start_video_ms)} · ${s.outcome} · ${s.points} pts · spread ${s.spread_m} m · hull ${s.hull_m2 ?? "–"} m² · ${s.frames} frames`}</title>
                  </rect>
                  <text x={i * 34 + 17} y={136 - h} fontSize={10} textAnchor="middle" fill="#444">{s.spread_m.toFixed(1)}</text>
                  <text x={i * 34 + 17} y={156} fontSize={9} textAnchor="middle" fill="#888">{s.points > 0 ? `+${s.points}` : s.outcome.slice(0, 4)}</text>
                </g>
              );
            })}
            <line x1={0} x2={Math.max(300, sp.length * 34)} y1={140} y2={140} stroke="#ccc" />
          </svg>
        )}
        <p className="sub" style={{ fontSize: 12, margin: "6px 0 0" }}>Spread = median distance of the attacking players to their centroid during the possession (m). Solid bars scored, light bars did not.</p>
      </div>
    </>
  );
}

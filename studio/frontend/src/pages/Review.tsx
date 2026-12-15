import { type CSSProperties, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, fmtVideo, type Job, ZARAGOZA_ID } from "../api";

type Cand = { player_id: number; jersey: string | null; ocr_votes: number };
type Chain = {
  chain_id: string; team_id: number; zaragoza: boolean; tracks: number[]; start_ms: number; end_ms: number;
  frames: number; candidates: Cand[]; ocr_total: number; assigned: number | null;
};
type Player = { player_name: string; jersey: string; team_id: number; photo_url: string | null;
  position?: string | null; height_cm?: number | null };

// Local photo (assets/players, served by /api/players/<id>/photo) or initials when it is missing.
function Avatar({ p }: { p?: Player }) {
  const box: CSSProperties = { width: 26, height: 26, borderRadius: "50%", flex: "none", background: "#F3F4F6",
    border: "1px solid var(--line)", objectFit: "cover", objectPosition: "top center" };
  if (p?.photo_url) return <img src={p.photo_url} alt="" style={box} loading="lazy" />;
  const ini = (p?.player_name ?? "?").split(/[.\s]+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("");
  return <span style={{ ...box, display: "inline-flex", alignItems: "center", justifyContent: "center",
    fontSize: 10, fontWeight: 700, color: "var(--ink)" }}>{ini}</span>;
}
type BoxAt = { t: number; box: [number, number, number, number] };

const W = 1280, H = 720;

export default function Review() {
  const { id = "" } = useParams();
  const [chains, setChains] = useState<Chain[]>([]);
  const [players, setPlayers] = useState<Record<number, Player>>({});
  const [side, setSide] = useState<"zgz" | "opp">("zgz");
  const [onlyOpen, setOnlyOpen] = useState(true);
  const [sel, setSel] = useState<Chain | null>(null);
  const [boxes, setBoxes] = useState<BoxAt[]>([]);
  const [nowMs, setNowMs] = useState(0);
  const [job, setJob] = useState<Job | null>(null);
  const videoRef = useRef<HTMLVideoElement>(null);

  const load = useCallback(() => fetch(`/api/games/${id}/review`).then((r) => r.json()).then((d) => {
    setChains(d.chains); setPlayers(d.players);
  }), [id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!job || job.status === "done" || job.status === "failed") { if (job?.status === "done") load(); return; }
    const tm = setInterval(() => api.job(job.id).then(setJob), 1500);
    return () => clearInterval(tm);
  }, [job, load]);
  useEffect(() => {
    let raf = 0;
    const tick = () => { const v = videoRef.current; if (v && v.readyState > 0) setNowMs(v.currentTime * 1000); raf = requestAnimationFrame(tick); };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);

  const open = async (c: Chain) => {
    setSel(c);
    setBoxes(await fetch(`/api/games/${id}/review/chain/${c.chain_id}/boxes`).then((r) => r.json()));
    const v = videoRef.current;
    if (v) { v.currentTime = Math.max(0, c.start_ms / 1000 - 0.5); v.play().catch(() => {}); }
  };
  const assign = async (c: Chain, pid: number | null) => {
    await fetch(`/api/games/${id}/review/chain/${c.chain_id}`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ player_id: pid }),
    });
    setChains((cs) => cs.map((x) => (x.chain_id === c.chain_id ? { ...x, assigned: pid } : x)));
    // jump to the next open chain of the same team
    const rest = list.filter((x) => x.chain_id !== c.chain_id && x.assigned == null);
    if (pid != null && rest.length) open(rest[0]);
  };
  const runIdentify = async () => {
    const r = await fetch(`/api/games/${id}/review/identify`, { method: "POST" });
    setJob(await r.json());
  };

  const list = useMemo(() => chains
    .filter((c) => (side === "zgz" ? c.team_id === ZARAGOZA_ID : c.team_id !== ZARAGOZA_ID))
    .filter((c) => !onlyOpen || c.assigned == null)
    .sort((a, b) => b.frames - a.frames), [chains, side, onlyOpen]);

  const total = chains.reduce((s, c) => s + c.frames, 0);
  const done = chains.filter((c) => c.assigned != null).reduce((s, c) => s + c.frames, 0);

  // Box of the selected chain at the current video time (nearest within 200 ms).
  let cur: BoxAt | null = null;
  if (boxes.length) {
    let lo = 0, hi = boxes.length - 1;
    while (lo < hi) { const m = (lo + hi) >> 1; if (boxes[m].t < nowMs) lo = m + 1; else hi = m; }
    const cand = [boxes[lo], boxes[Math.max(0, lo - 1)]].sort((a, b) => Math.abs(a.t - nowMs) - Math.abs(b.t - nowMs))[0];
    if (Math.abs(cand.t - nowMs) < 200) cur = cand;
  }

  const name = (pid: number) => players[pid] ? `#${players[pid].jersey} ${players[pid].player_name}` : String(pid);

  return (
    <>
      <div className="row">
        <Link to={`/games/${id}`} className="sub" style={{ margin: 0 }}>← Game</Link>
        <button className="btn ghost" onClick={runIdentify} disabled={job?.status === "running"}>
          {job?.status === "running" ? "Identifying…" : "Re-run auto identification"}</button>
      </div>
      <h1>Review · who is who</h1>
      <p className="sub">Each card is one player followed over time (tracks joined automatically). The official lineups leave only the 5 players on court;
        pick the right one and every frame of the card gets her name.</p>
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="row" style={{ marginBottom: 6 }}>
          <b>{total ? Math.round((done / total) * 100) : 0}% of the tracked player time identified</b>
          <span className="sub" style={{ margin: 0 }}>{chains.length} chains · {chains.filter((c) => c.assigned != null).length} assigned</span>
        </div>
        <div className="progress"><div style={{ width: `${total ? (done / total) * 100 : 0}%` }} /></div>
      </div>
      {chains.length === 0 ? <div className="card empty">No tracking chains yet. Process some tracking first, then run the auto identification.</div> : (
        <div className="layout">
          <div className="card">
            <div className="row">
              <div className="toggle">
                <button className={side === "zgz" ? "on" : ""} onClick={() => setSide("zgz")}>Zaragoza</button>
                <button className={side === "opp" ? "on" : ""} onClick={() => setSide("opp")}>Opponent</button>
              </div>
              <label className="sub" style={{ margin: 0 }}><input type="checkbox" checked={onlyOpen} onChange={(e) => setOnlyOpen(e.target.checked)} /> only unassigned</label>
            </div>
            <div style={{ display: "grid", gap: 10 }}>
              {list.map((c) => (
                <div key={c.chain_id} className="card" style={{ padding: 10, display: "grid", gridTemplateColumns: "84px 1fr", gap: 12,
                  borderColor: sel?.chain_id === c.chain_id ? "var(--red)" : undefined }}>
                  <img src={`/api/games/${id}/review/thumb/${c.chain_id}.jpg`} alt="" onClick={() => open(c)}
                    style={{ width: 84, height: 112, objectFit: "cover", borderRadius: 8, cursor: "pointer", background: "#eee" }} />
                  <div>
                    <div className="row" style={{ marginBottom: 6 }}>
                      <span><b>{fmtVideo(c.start_ms)}</b> · {((c.end_ms - c.start_ms) / 1000).toFixed(1)} s · {c.tracks.length} track{c.tracks.length > 1 ? "s" : ""}</span>
                      <button className="btn ghost" style={{ padding: "3px 10px" }} onClick={() => open(c)}>▶ Watch</button>
                    </div>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      {c.candidates.map((p) => (
                        <button key={p.player_id} onClick={() => assign(c, c.assigned === p.player_id ? null : p.player_id)}
                          className="btn" style={{ padding: "3px 10px 3px 3px", fontSize: 12, display: "inline-flex", alignItems: "center", gap: 6,
                            background: c.assigned === p.player_id ? (c.team_id === ZARAGOZA_ID ? "var(--red)" : "var(--navy)") : "#fff",
                            color: c.assigned === p.player_id ? "#fff" : "var(--ink)", border: "1px solid var(--line)" }}>
                          <Avatar p={players[p.player_id]} />
                          {name(p.player_id)}
                          {(players[p.player_id]?.position || players[p.player_id]?.height_cm) && (
                            <span style={{ color: "var(--muted, #6B7280)", fontWeight: 600 }}>
                              {[players[p.player_id]?.position, players[p.player_id]?.height_cm ? `${players[p.player_id]?.height_cm} cm` : null]
                                .filter(Boolean).join(" · ")}
                            </span>)}
                          {p.ocr_votes > 0 && <span className="chip ok" style={{ marginLeft: 6 }}>#{p.jersey} seen ×{p.ocr_votes}</span>}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              ))}
              {list.length === 0 && <div className="empty">All chains of this team are assigned. 🎉</div>}
            </div>
          </div>
          <div style={{ position: "sticky", top: 90, alignSelf: "start" }}>
            <div className="card">
              <h2>{sel ? `Who is this? · ${fmtVideo(sel.start_ms)}` : "Pick a card to watch it"}</h2>
              <div style={{ position: "relative" }}>
                <video ref={videoRef} src={api.videoUrl(id)} controls muted preload="metadata" />
                <svg viewBox={`0 0 ${W} ${H}`} style={{ position: "absolute", left: 0, top: 0, width: "100%", aspectRatio: "16 / 9", pointerEvents: "none" }}>
                  {cur && <rect x={cur.box[0]} y={cur.box[1]} width={cur.box[2] - cur.box[0]} height={cur.box[3] - cur.box[1]}
                    fill="none" stroke="#ffd400" strokeWidth={4} />}
                </svg>
              </div>
              {sel && <p className="sub" style={{ marginTop: 8, marginBottom: 0 }}>The yellow box follows this player. If the box jumps to another player, the tracker mixed them up: assign the player she is for most of the clip.</p>}
            </div>
          </div>
        </div>
      )}
    </>
  );
}

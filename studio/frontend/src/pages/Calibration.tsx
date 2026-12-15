import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { fmtVideo } from "../api";
import { Court, CourtText } from "../components/Court";
import { projectedPath } from "../courtGeometry";

type KP = { name: string; x: number; y: number };
type Pair = { img: [number, number]; court: [number, number]; name: string };
type Seed = { id: string; video_ms: number; H: number[][]; method: string };
type Solve = { H: number[][]; H_refined: number[][]; mean_error_px: number; errors_px: number[];
  refine: { ok: boolean; inliers_before?: number; inliers_after?: number } };
type Period = { period: number; start_ms: number; end_ms: number };

const W = 1280, H = 720;

function parseTime(s: string): number | null {
  const p = s.trim().split(":").map(Number);
  if (p.some(Number.isNaN)) return null;
  const sec = p.reduce((a, v) => a * 60 + v, 0);
  return sec * 1000;
}

export default function Calibration() {
  const { id = "" } = useParams();
  const [kps, setKps] = useState<KP[]>([]);
  const [periods, setPeriods] = useState<Period[]>([]);
  const [seeds, setSeeds] = useState<Seed[]>([]);
  const [t, setT] = useState<number | null>(null);
  const [timeText, setTimeText] = useState("");
  const [pending, setPending] = useState<[number, number] | null>(null);
  const [pairs, setPairs] = useState<Pair[]>([]);
  const [sol, setSol] = useState<Solve | null>(null);
  const [useRefined, setUseRefined] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);

  const loadSeeds = useCallback(() => fetch(`/api/games/${id}/calibration`).then((r) => r.json()).then(setSeeds), [id]);
  useEffect(() => {
    fetch("/api/court/keypoints").then((r) => r.json()).then(setKps);
    fetch(`/api/games/${id}/periods`).then((r) => r.json()).then((p: Period[]) => {
      setPeriods(p);
      if (p.length) openFrame(p[0].start_ms + 5000);
    });
    loadSeeds();
  }, [id, loadSeeds]);  // eslint-disable-line react-hooks/exhaustive-deps

  const openFrame = (ms: number, keep?: Seed) => {
    const v = Math.round(ms / 40) * 40;                    // whole 25 fps frames
    setT(v); setTimeText(fmtVideo(v)); setPairs([]); setPending(null); setErr(null); setSavedMsg(null);
    setSol(keep ? { H: keep.H, H_refined: keep.H, mean_error_px: 0, errors_px: [], refine: { ok: true } } : null);
  };

  const clickImage = (e: React.MouseEvent) => {
    const r = svgRef.current!.getBoundingClientRect();
    setPending([((e.clientX - r.left) / r.width) * W, ((e.clientY - r.top) / r.height) * H]);
  };
  const clickKp = (k: KP) => {
    if (!pending) { setErr("First click the point on the frame, then the same point on the court."); return; }
    setPairs((ps) => [...ps.filter((p) => p.name !== k.name), { img: pending, court: [k.x, k.y], name: k.name }]);
    setPending(null); setErr(null); setSol(null);
  };

  const solve = async () => {
    setErr(null);
    const r = await fetch(`/api/games/${id}/calibration/solve`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ t, pairs: pairs.map((p) => ({ img: p.img, court: p.court })) }),
    });
    if (!r.ok) { setErr(await r.text()); return; }
    const s = (await r.json()) as Solve;
    setSol(s); setUseRefined(s.refine.ok);
  };
  const save = async () => {
    if (!sol || t == null) return;
    await fetch(`/api/games/${id}/calibration`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ t, H: useRefined ? sol.H_refined : sol.H, refined: useRefined, error_px: sol.mean_error_px }),
    });
    setSavedMsg("Saved. The tracker will start from this frame and come back to it after camera cuts."); loadSeeds();
  };
  const del = async (sid: string) => { await fetch(`/api/games/${id}/calibration/${sid}`, { method: "DELETE" }); loadSeeds(); };

  const Hshow = sol ? (useRefined ? sol.H_refined : sol.H) : null;
  const used = new Map(pairs.map((p, i) => [p.name, i + 1]));

  return (
    <>
      <div className="row">
        <Link to={`/games/${id}`} className="sub" style={{ margin: 0 }}>← Game</Link>
        <Link to={`/process/${id}`} className="btn">Go to Processing →</Link>
      </div>
      <h1>Court calibration</h1>
      <p className="sub">Tell the tracker where the court is in a few frames: click a point on the frame, then the same point on the court.
        4–6 well spread points are enough (key corners, free-throw line, baseline corners, centre line). Do one frame looking at each basket.</p>
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="row" style={{ marginBottom: 0 }}>
          <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
            {periods.map((p) => <button key={p.period} className="btn ghost" onClick={() => openFrame(p.start_ms + 5000)}>Q{p.period} start</button>)}
            <input type="text" style={{ width: 110 }} value={timeText} onChange={(e) => setTimeText(e.target.value)} />
            <button className="btn ghost" onClick={() => { const ms = parseTime(timeText); if (ms != null) openFrame(ms); }}>Open</button>
            <button className="btn ghost" onClick={() => t != null && openFrame(t - 2000)}>−2 s</button>
            <button className="btn ghost" onClick={() => t != null && openFrame(t + 2000)}>+2 s</button>
          </div>
          <span className="sub" style={{ margin: 0 }}>Pick a frame with the main camera and many court lines visible.</span>
        </div>
      </div>
      <div className="layout">
        <div className="card">
          <div className="row"><b>Frame · video {t != null ? fmtVideo(t) : "–"}</b>
            {pending ? <span className="chip warn">Now click this point on the court →</span> : <span className="chip">Click a point on the frame</span>}</div>
          {t != null && (
            <div style={{ position: "relative" }}>
              <img src={`/api/games/${id}/labelling/image/${t}`} style={{ width: "100%", display: "block", borderRadius: 8 }} draggable={false} />
              <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} onClick={clickImage}
                style={{ position: "absolute", inset: 0, width: "100%", height: "100%", cursor: "crosshair" }}>
                {Hshow && <path d={projectedPath(Hshow)} fill="none" stroke="#ffd400" strokeWidth={2.2} />}
                {pairs.map((p, i) => (
                  <g key={p.name}>
                    <circle cx={p.img[0]} cy={p.img[1]} r={9} fill="#c8102e" stroke="#fff" strokeWidth={2} />
                    <text x={p.img[0]} y={p.img[1] + 4} fontSize={11} fontWeight={800} fill="#fff" textAnchor="middle">{i + 1}</text>
                  </g>
                ))}
                {pending && <circle cx={pending[0]} cy={pending[1]} r={10} fill="none" stroke="#ffd400" strokeWidth={3} />}
              </svg>
            </div>
          )}
          {sol && (
            <div className="row" style={{ marginTop: 10 }}>
              <span>
                {sol.mean_error_px > 0 && <span className="chip">click error {sol.mean_error_px} px</span>}{" "}
                {sol.refine.inliers_after != null && <span className={`chip ${sol.refine.ok ? "ok" : "warn"}`}>
                  lines matched {Math.round((sol.refine.inliers_after ?? 0) * 100)}%</span>}
              </span>
              <div className="toggle">
                <button className={!useRefined ? "on" : ""} onClick={() => setUseRefined(false)}>My points</button>
                <button className={useRefined ? "on" : ""} onClick={() => setUseRefined(true)}>Snapped to lines</button>
              </div>
            </div>
          )}
          <div className="row" style={{ marginTop: 10 }}>
            <button className="btn ghost" onClick={() => { setPairs([]); setSol(null); }}>Clear points</button>
            <div style={{ display: "flex", gap: 8 }}>
              <button className="btn" disabled={pairs.length < 4} onClick={solve}>Solve ({pairs.length}/4+)</button>
              <button className="btn" disabled={!sol || sol.mean_error_px === 0 && pairs.length === 0} onClick={save}>Save calibration</button>
            </div>
          </div>
          {err && <pre className="log">{err}</pre>}
          {savedMsg && <div className="chip ok" style={{ marginTop: 8, display: "inline-block" }}>{savedMsg}</div>}
        </div>
        <div>
          <div className="card">
            <h2>Court points</h2>
            <Court height={260}>
              {kps.map((k) => {
                const n = used.get(k.name);
                return (
                  <g key={k.name} onClick={() => clickKp(k)} style={{ cursor: "pointer" }}>
                    <title>{k.name}</title>
                    <circle cx={k.x} cy={k.y} r={n ? 0.42 : 0.3} fill={n ? "#c8102e" : pending ? "#ffd400" : "#fff"} stroke="#333" strokeWidth={0.06} />
                    {n && <CourtText x={k.x} y={k.y} size={0.38} color="#fff">{n}</CourtText>}
                  </g>
                );
              })}
            </Court>
            <p className="sub" style={{ fontSize: 12, margin: "8px 0 0" }}>Near side = the sideline closest to the camera. Hover a point to see its name.</p>
            {pairs.length > 0 && (
              <table style={{ marginTop: 8 }}><tbody>
                {pairs.map((p, i) => (
                  <tr key={p.name}><td><b>{i + 1}</b></td><td>{p.name}</td>
                    <td>{sol?.errors_px[i] != null ? `${sol.errors_px[i]} px` : ""}</td>
                    <td><button className="btn ghost" style={{ padding: "2px 8px" }} onClick={() => { setPairs((ps) => ps.filter((x) => x.name !== p.name)); setSol(null); }}>✕</button></td></tr>
                ))}
              </tbody></table>
            )}
          </div>
          <div className="card" style={{ marginTop: 16 }}>
            <h2>Saved calibrations ({seeds.length})</h2>
            {seeds.length === 0 ? <p className="sub" style={{ margin: 0 }}>None yet. Save at least one frame per basket.</p> : (
              <table><tbody>
                {seeds.sort((a, b) => a.video_ms - b.video_ms).map((s) => (
                  <tr key={s.id}>
                    <td><a href="#" onClick={(e) => { e.preventDefault(); openFrame(s.video_ms, s); }}>{fmtVideo(s.video_ms)}</a></td>
                    <td className="sub" style={{ margin: 0 }}>{s.method}</td>
                    <td><button className="btn ghost" style={{ padding: "2px 8px" }} onClick={() => del(s.id)}>✕</button></td>
                  </tr>
                ))}
              </tbody></table>
            )}
          </div>
        </div>
      </div>
    </>
  );
}

import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { fmtVideo } from "../api";

type Box = { x0: number; y0: number; x1: number; y1: number; conf?: number; cls: number | null; suggested?: number | null; colour?: number[] | null };
type Status = { frames: number[]; labelled: number[]; counts: Record<string, number>; classes: string[] };

const CLS = [
  { name: "Zaragoza", key: "1", colour: "#c8102e" },
  { name: "Opponent", key: "2", colour: "#1f3a5f" },
  { name: "Referee", key: "3", colour: "#8a8a8a" },
  { name: "Ball", key: "4", colour: "#f08c00" },
];
const W = 1280, H = 720;

export default function Labelling() {
  const { id = "" } = useParams();
  const [status, setStatus] = useState<Status | null>(null);
  const [idx, setIdx] = useState(0);
  const [boxes, setBoxes] = useState<Box[]>([]);
  const [saved, setSaved] = useState(false);
  const [sel, setSel] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [drag, setDrag] = useState<{ x: number; y: number; x2: number; y2: number; hit: number | null } | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);

  const loadStatus = useCallback(() => fetch(`/api/games/${id}/labelling`).then((r) => r.json()).then(setStatus), [id]);
  useEffect(() => { loadStatus(); }, [loadStatus]);

  const t = status?.frames[idx];
  useEffect(() => {
    if (t == null) return;
    setLoading(true); setSel(null);
    fetch(`/api/games/${id}/labelling/frame/${t}`).then((r) => r.json()).then((d) => {
      setBoxes(d.boxes); setSaved(d.saved); setLoading(false);
    });
  }, [id, t]);

  const save = useCallback(async () => {
    if (t == null) return;
    const r = await fetch(`/api/games/${id}/labelling/frame/${t}`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ boxes }),
    });
    if (r.ok) { setSaved(true); loadStatus(); }
  }, [id, t, boxes, loadStatus]);

  const go = useCallback(async (d: number) => {
    if (!status) return;
    if (boxes.some((b) => b.cls != null)) await save();
    setIdx((i) => Math.min(status.frames.length - 1, Math.max(0, i + d)));
  }, [status, boxes, save]);

  const removeBox = useCallback((i: number | null) => {
    if (i == null) return;
    setBoxes((bs) => bs.filter((_, j) => j !== i)); setSel(null); setSaved(false);
  }, []);

  const clearSuggestions = useCallback(() => {
    setBoxes((bs) => bs.filter((b) => b.cls != null)); setSel(null); setSaved(false);
  }, []);

  const assign = useCallback((c: number) => {
    if (sel == null) return;
    setBoxes((bs) => bs.map((b, i) => (i === sel ? { ...b, cls: c } : b)));
    setSaved(false);
    const next = boxes.findIndex((b, i) => i > sel && b.cls == null);   // jump to the next unassigned box
    setSel(next >= 0 ? next : null);
  }, [sel, boxes]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).tagName === "INPUT") return;
      if (["1", "2", "3", "4"].includes(e.key)) assign(Number(e.key) - 1);
      else if (e.key === "x" || e.key === "Backspace" || e.key === "Delete") {
        e.preventDefault(); removeBox(sel);
      } else if (e.key === "Enter") {
        setBoxes((bs) => bs.map((b) => (b.cls == null && b.suggested != null ? { ...b, cls: b.suggested } : b))); setSaved(false);
      } else if (e.key === "ArrowRight" || e.key === "n") go(1);
      else if (e.key === "ArrowLeft" || e.key === "p") go(-1);
      else if (e.key === "s") save();
      else if (e.key === "Tab") {
        e.preventDefault();
        const next = boxes.findIndex((b, i) => i > (sel ?? -1) && b.cls == null);
        setSel(next >= 0 ? next : boxes.findIndex((b) => b.cls == null));
      } else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [assign, go, save, sel, boxes]);

  const toImg = (e: React.MouseEvent) => {
    const r = svgRef.current!.getBoundingClientRect();
    return { x: ((e.clientX - r.left) / r.width) * W, y: ((e.clientY - r.top) / r.height) * H };
  };

  const sample = async () => {
    setMsg("Picking frames of live play…");
    await fetch(`/api/games/${id}/labelling/sample`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ n: 300 }) });
    setMsg(null); setIdx(0); loadStatus();
  };
  const exportDs = async () => {
    setMsg("Exporting…");
    const d = await fetch("/api/labelling/export", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }).then((r) => r.json());
    setMsg(`Dataset ${d.dataset}: ${d.train} train + ${d.val} val frames, ${d.boxes} boxes`);
  };

  if (!status) return <div className="empty">Loading…</div>;
  const done = new Set(status.labelled);
  const unassigned = boxes.filter((b) => b.cls == null).length;

  return (
    <>
      <div className="row">
        <Link to={`/games/${id}`} className="sub" style={{ margin: 0 }}>← Game</Link>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn ghost" onClick={sample}>{status.frames.length ? "Re-sample frames" : "Sample 300 frames"}</button>
          <button className="btn" onClick={exportDs} disabled={!status.labelled.length}>Export training dataset</button>
        </div>
      </div>
      <h1>Labelling</h1>
      <p className="sub">Teach the detector who is who: Zaragoza, opponent, referees and the ball. The model proposes the boxes; you only confirm or fix them.</p>
      {msg && <div className="card" style={{ marginBottom: 12 }}>{msg}</div>}
      {!status.frames.length ? (
        <div className="card empty">No frames yet. Click <b>Sample 300 frames</b> to pick frames of live play from this game.</div>
      ) : (
        <div className="layout">
          <div className="card">
            <div className="row">
              <b>Frame {idx + 1} / {status.frames.length} · video {fmtVideo(t ?? 0)}</b>
              <span>
                {saved ? <span className="chip ok">Saved</span> : <span className="chip warn">Not saved</span>}{" "}
                <span className="chip">{unassigned} unassigned</span>
              </span>
            </div>
            <div style={{ position: "relative" }}>
              <img src={`/api/games/${id}/labelling/image/${t}`} style={{ width: "100%", display: "block", borderRadius: 8, opacity: loading ? 0.4 : 1 }} draggable={false} />
              <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", cursor: "crosshair" }}
                onMouseDown={(e) => { const g = (e.target as Element).closest("g[data-i]"); const p = toImg(e); setDrag({ x: p.x, y: p.y, x2: p.x, y2: p.y, hit: g ? Number(g.getAttribute("data-i")) : null }); }}
                onMouseMove={(e) => { if (drag) { const p = toImg(e); setDrag({ ...drag, x2: p.x, y2: p.y }); } }}
                onMouseUp={() => {
                  if (drag && Math.abs(drag.x2 - drag.x) > 6 && Math.abs(drag.y2 - drag.y) > 6) {
                    // a drag always draws a new box, even when it starts on top of an existing one
                    const nb: Box = { x0: Math.min(drag.x, drag.x2), y0: Math.min(drag.y, drag.y2), x1: Math.max(drag.x, drag.x2), y1: Math.max(drag.y, drag.y2), cls: null };
                    setBoxes((bs) => [...bs, nb]); setSel(boxes.length); setSaved(false);
                  } else if (drag) {
                    setSel(drag.hit); // a plain click selects the box under the cursor (or clears the selection)
                  }
                  setDrag(null);
                }}>
                {boxes.map((b, i) => {
                  const c = b.cls != null ? CLS[b.cls].colour : b.suggested != null ? CLS[b.suggested].colour : "#ffffff";
                  return (
                    <g key={i} data-i={i} style={{ cursor: "pointer" }} onContextMenu={(e) => { e.preventDefault(); removeBox(i); }}>
                      <rect x={b.x0} y={b.y0} width={b.x1 - b.x0} height={b.y1 - b.y0} fill="none" stroke="#000" strokeOpacity={0.45}
                        strokeWidth={sel === i ? 7 : 5} />
                      <rect x={b.x0} y={b.y0} width={b.x1 - b.x0} height={b.y1 - b.y0} fill={b.cls != null ? c + "33" : "transparent"}
                        stroke={c} strokeWidth={sel === i ? 4 : 2.5} strokeDasharray={b.cls == null ? "7 4" : undefined} />
                      {b.cls == null && b.suggested != null && (
                        <text x={b.x0 + 2} y={b.y0 - 4} fontSize={13} fontWeight={800} fill={c} stroke="#fff" strokeWidth={3} paintOrder="stroke">{CLS[b.suggested].name}?</text>
                      )}
                    </g>
                  );
                })}
                {drag && <rect x={Math.min(drag.x, drag.x2)} y={Math.min(drag.y, drag.y2)} width={Math.abs(drag.x2 - drag.x)} height={Math.abs(drag.y2 - drag.y)} fill="none" stroke="#fff" strokeDasharray="4 3" strokeWidth={2} />}
              </svg>
            </div>
            <div className="row" style={{ marginTop: 10 }}>
              <button className="btn ghost" onClick={() => go(-1)} disabled={idx === 0}>← Previous</button>
              <div style={{ display: "flex", gap: 6 }}>
                {CLS.map((c, i) => (
                  <button key={c.name} className="btn" style={{ background: c.colour }} disabled={sel == null} onClick={() => assign(i)}>{c.key} · {c.name}</button>
                ))}
                <button className="btn ghost" style={{ color: "#b3121f", borderColor: "#b3121f" }} disabled={sel == null} onClick={() => removeBox(sel)}>✕ Delete box</button>
                <button className="btn ghost" title="Remove every box that has no class yet" onClick={clearSuggestions}>Clear unassigned</button>
              </div>
              <button className="btn" onClick={() => go(1)}>Save & next →</button>
            </div>
          </div>
          <div>
            <div className="card">
              <h2>Progress</h2>
              <div className="progress"><div style={{ width: `${(status.labelled.length / status.frames.length) * 100}%` }} /></div>
              <p style={{ margin: "4px 0 12px" }}><b>{status.labelled.length}</b> of {status.frames.length} frames labelled</p>
              <div className="kpis" style={{ gridTemplateColumns: "repeat(2, 1fr)" }}>
                {CLS.map((c) => (
                  <div className="kpi" key={c.name}><b style={{ color: c.colour }}>{status.counts[c.name.toLowerCase()] ?? 0}</b><span>{c.name} boxes</span></div>
                ))}
              </div>
            </div>
            <div className="card" style={{ marginTop: 16 }}>
              <h2>How to label</h2>
              <table><tbody>
                <tr><td><b>Click</b> a box</td><td>select it</td></tr>
                <tr><td><b>1 2 3 4</b></td><td>Zaragoza · Opponent · Referee · Ball</td></tr>
                <tr><td><b>Enter</b></td><td>accept all suggestions (dashed, with “?”)</td></tr>
                <tr><td><b>Tab</b></td><td>next unassigned box</td></tr>
                <tr><td><b>X</b> / Delete / right-click</td><td>remove box (crowd, bench, coaches)</td></tr>
                <tr><td><b>Drag</b> anywhere</td><td>draw a new box (also on top of another box)</td></tr>
                <tr><td><b>→ / ←</b></td><td>save & next · previous</td></tr>
              </tbody></table>
              <p className="sub" style={{ marginTop: 10, marginBottom: 0 }}>Boxes left unassigned are not saved (they count as background). Label every player on the court, even half hidden.</p>
            </div>
            <div className="card" style={{ marginTop: 16 }}>
              <h2>Frames</h2>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 4, maxHeight: 180, overflow: "auto" }}>
                {status.frames.map((f, i) => (
                  <button key={f} onClick={() => setIdx(i)} style={{ width: 34, fontSize: 11, padding: "3px 0", borderRadius: 5, border: "1px solid var(--line)",
                    background: i === idx ? "var(--red)" : done.has(f) ? "#e5f4ec" : "#fff", color: i === idx ? "#fff" : "#444" }}>{i + 1}</button>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

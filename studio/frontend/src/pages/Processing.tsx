import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, fmtVideo, type Job } from "../api";

type Period = { period: number; start_ms: number; end_ms: number };
type ExtJob = Job & { labels?: string[]; progress?: number; range?: [number, number]; model?: string };

export default function Processing() {
  const { id = "" } = useParams();
  const [periods, setPeriods] = useState<Period[]>([]);
  const [seeds, setSeeds] = useState<number>(0);
  const [model, setModel] = useState<{ model: string; trained: boolean } | null>(null);
  const [range, setRange] = useState<[number, number] | null>(null);
  const [job, setJob] = useState<ExtJob | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    fetch(`/api/games/${id}/periods`).then((r) => r.json()).then(setPeriods);
    fetch(`/api/games/${id}/calibration`).then((r) => r.json()).then((s) => setSeeds(s.length));
    fetch("/api/process/model").then((r) => r.json()).then(setModel);
  }, [id]);
  useEffect(() => {
    if (!job || job.status === "done" || job.status === "failed") return;
    const tm = setInterval(() => api.job(job.id).then((j) => setJob(j as ExtJob)), 1500);
    return () => clearInterval(tm);
  }, [job]);

  const start = async () => {
    if (!range) return;
    setErr(null);
    const r = await fetch(`/api/games/${id}/process`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ start_ms: range[0], end_ms: range[1] }),
    });
    if (!r.ok) { setErr(await r.text()); return; }
    setJob(await r.json());
  };

  const durMin = range ? (range[1] - range[0]) / 60000 : 0;
  const estMin = durMin * 25 * 60 * 0.09 / 60 * 1.3;       // ~0.09 s/frame on the M5, plus calibration and tracking
  const overall = job ? ((job.step - 1) + (job.progress ?? 0)) / job.steps : 0;

  return (
    <>
      <div className="row">
        <Link to={`/games/${id}`} className="sub" style={{ margin: 0 }}>← Game</Link>
        <Link to={`/calibrate/${id}`} className="btn ghost">Court calibration</Link>
      </div>
      <h1>Processing</h1>
      <p className="sub">Run the tracker on part of the game: every frame (25 fps) → players and ball → court position in metres → tracks → saved in the Zaragoza Universe.</p>
      <div className="layout">
        <div className="card">
          <h2>1 · What to process</h2>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
            {periods.length > 0 && (
              <button className={`btn ${range && range[1] - range[0] === 60000 ? "" : "ghost"}`}
                onClick={() => setRange([periods[0].start_ms, periods[0].start_ms + 60000])}>Test · first minute</button>
            )}
            {periods.map((p) => (
              <button key={p.period} className={`btn ${range?.[0] === p.start_ms && range?.[1] === p.end_ms ? "" : "ghost"}`}
                onClick={() => setRange([p.start_ms, p.end_ms])}>
                Q{p.period} · {Math.round((p.end_ms - p.start_ms) / 60000)} min of video
              </button>
            ))}
          </div>
          {range && <p>From <b>{fmtVideo(range[0])}</b> to <b>{fmtVideo(range[1])}</b> of the video · {durMin.toFixed(1)} min ·
            about <b>{estMin < 60 ? `${Math.max(1, Math.round(estMin))} min` : `${(estMin / 60).toFixed(1)} h`}</b> on the M5.</p>}
          <h2 style={{ marginTop: 18 }}>2 · Checks</h2>
          <table><tbody>
            <tr><td>Court calibrations</td><td>{seeds > 0 ? <span className="chip ok">{seeds} saved</span>
              : <span className="chip warn">none — <Link to={`/calibrate/${id}`}>calibrate first</Link></span>}</td></tr>
            <tr><td>Detector</td><td>{model && (model.trained ? <span className="chip ok">{model.model} (trained on your labels)</span>
              : <span className="chip warn">{model.model} (generic; teams by jersey colour)</span>)}</td></tr>
          </tbody></table>
          <div style={{ marginTop: 16 }}>
            <button className="btn" disabled={!range || seeds === 0 || job?.status === "running"} onClick={start}>Start processing</button>
          </div>
          {err && <pre className="log">{err}</pre>}
        </div>
        <div className="card" style={{ alignSelf: "start" }}>
          <h2>Progress</h2>
          {!job ? <p className="sub" style={{ margin: 0 }}>Nothing running. Keep the Terminal with the Studio open while it works.</p> : (
            <>
              <div className="progress"><div style={{ width: `${overall * 100}%` }} /></div>
              <p style={{ marginTop: 4 }}><b>{job.status === "done" ? "Done" : job.status === "failed" ? "Failed" : `${Math.round(overall * 100)}%`}</b>
                {job.status === "running" && <> · step {job.step}/{job.steps}: {job.current}</>}</p>
              <table><tbody>
                {(job.labels ?? []).map((l, i) => (
                  <tr key={l}><td>{i + 1}</td><td>{l}</td>
                    <td>{i + 1 < job.step || job.status === "done" ? "✓" : i + 1 === job.step ? `${Math.round((job.progress ?? 0) * 100)}%` : ""}</td></tr>
                ))}
              </tbody></table>
              {job.status === "done" && <Link className="btn" style={{ display: "inline-block", marginTop: 12 }}
                to={`/games/${id}?t=${job.range?.[0] ?? ""}`}>Watch the tracking</Link>}
              {job.status === "failed" && <pre className="log">{job.log.map((l) => `$ ${l.cmd} → ${l.returncode}\n${l.stdout}`).join("\n")}</pre>}
            </>
          )}
        </div>
      </div>
    </>
  );
}

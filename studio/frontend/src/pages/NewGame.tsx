import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type FebGame, type Job, teamShort } from "../api";

export default function NewGame() {
  const [games, setGames] = useState<FebGame[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [videoPath, setVideoPath] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { api.febGames().then(setGames).catch((e) => setError(String(e))); }, []);
  useEffect(() => {
    if (!job || job.status === "done" || job.status === "failed") return;
    const t = setInterval(() => api.job(job.id).then(setJob), 1500);
    return () => clearInterval(t);
  }, [job]);

  const start = async () => {
    if (selected == null) return;
    setError(null);
    try { setJob(await api.importGame(selected, videoPath)); } catch (e) { setError(String(e)); }
  };
  const sel = games.find((g) => g.game_id === selected);

  return (
    <>
      <h1>New game</h1>
      <p className="sub">Pick a Zaragoza game from the LF Endesa calendar and, if you have it, the broadcast video.
        The Studio builds the official layer, syncs the video with the game clock (scorebug OCR) and validates everything.</p>
      <div className="layout">
        <div className="card">
          <h2>1 · LF Endesa 2026-27 — Casademont Zaragoza</h2>
          <table>
            <thead><tr><th>Rd</th><th>Date</th><th>Game</th><th>Score</th><th>Status</th></tr></thead>
            <tbody>
              {games.map((g) => (
                <tr key={g.game_id} onClick={() => g.played && setSelected(g.game_id)}
                  style={{ cursor: g.played ? "pointer" : "default", background: selected === g.game_id ? "#fbe9ec" : undefined,
                    opacity: g.played ? 1 : 0.45 }}>
                  <td>{g.round}</td>
                  <td>{g.date}</td>
                  <td>{teamShort(g.home)} – {teamShort(g.away)}</td>
                  <td>{g.played ? `${g.home_pts}–${g.away_pts}` : "—"}</td>
                  <td>
                    {g.in_studio ? <span className="chip ok">In Studio</span>
                      : g.has_feb_data ? <span className="chip">FEB data ready</span>
                      : g.played ? <span className="chip warn">To download</span> : <span className="chip">Not played</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card" style={{ alignSelf: "start" }}>
          <h2>2 · Video and import</h2>
          {sel ? <p><b>{teamShort(sel.home)} – {teamShort(sel.away)}</b> · round {sel.round} · FEB id {sel.game_id}</p>
            : <p className="sub">Select a played game on the left.</p>}
          <label className="sub" style={{ display: "block", margin: "8px 0 6px" }}>Broadcast video (full path on this Mac, optional)</label>
          <input type="text" placeholder="/Users/tomascosta/Downloads/....mp4" value={videoPath} onChange={(e) => setVideoPath(e.target.value)} />
          <p className="sub" style={{ fontSize: 12, marginTop: 6 }}>Tip: in Finder, select the file and press ⌥⌘C to copy its path.</p>
          <button className="btn" disabled={selected == null || (job?.status === "running")} onClick={start}>Import game</button>
          {error && <pre className="log">{error}</pre>}
          {job && (
            <div style={{ marginTop: 14 }}>
              <div className="row"><b>{job.status === "done" ? "Done" : job.status === "failed" ? "Failed" : `Step ${job.step} of ${job.steps}`}</b>
                <span className="sub" style={{ margin: 0 }}>{job.current}</span></div>
              <div className="progress"><div style={{ width: `${(job.status === "done" ? 1 : (job.step - 1) / job.steps) * 100}%` }} /></div>
              {job.status === "done" && <Link className="btn ghost" to={`/games/${job.game_id}`}>Open game</Link>}
              {job.log.length > 0 && <pre className="log">{job.log.map((l) => `$ ${l.cmd} → ${l.returncode}\n${l.stdout}${l.stderr}`).join("\n")}</pre>}
            </div>
          )}
        </div>
      </div>
    </>
  );
}

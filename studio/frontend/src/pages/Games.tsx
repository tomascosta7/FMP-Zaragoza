import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Game, teamShort } from "../api";
import { Crest } from "../components/Crest";

const STATUS: Record<string, { label: string; cls: string }> = {
  official_only: { label: "Official data", cls: "" },
  synced: { label: "Video synced", cls: "warn" },
  tracked_partial: { label: "Tracking (partial)", cls: "ok" },
  tracked: { label: "Tracked", cls: "ok" },
};

export default function Games() {
  const [games, setGames] = useState<Game[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.games().then(setGames).catch((e) => setError(String(e))); }, []);

  const STEPS = ["official_only", "synced", "tracked_partial", "tracked"];
  return (
    <>
      <div className="page-head">
        <div><h1>Tracking Studio</h1>
          <p className="sub">Official play-by-play, broadcast video synced to the game clock and our own player tracking, game by game.</p></div>
        <Link to="/new" className="btn">+ New game</Link>
      </div>
      {error && <div className="card empty">Could not load games: {error}</div>}
      {games && games.length === 0 && <div className="card empty">No games yet. Add one in <Link to="/new">New game</Link>.</div>}
      <div className="gtiles">
        {games?.map((g) => {
          const st = STATUS[g.status] ?? { label: g.status, cls: "" };
          const step = Math.max(0, STEPS.indexOf(g.status));
          return (
            <Link key={g.game_id} to={`/games/${g.game_id}`} className="gtile">
              <div className="gtile-top">
                <div className="gtile-meta">
                  <img src={`/api/competitions/${encodeURIComponent(g.competition)}/logo`} alt="" onError={(e) => ((e.target as HTMLImageElement).style.display = "none")} />
                  <span>{g.competition} · {g.date}</span><span className="v">{g.venue}</span>
                </div>
                <div className="gtile-match">
                  <div className="t"><Crest teamId={g.home_team_id} name={g.home_team} /><b>{teamShort(g.home_team)}</b></div>
                  <div className="sc"><span className={g.home_score > g.away_score ? "w" : ""}>{g.home_score}</span><i>–</i>
                    <span className={g.away_score > g.home_score ? "w" : ""}>{g.away_score}</span></div>
                  <div className="t"><Crest teamId={g.away_team_id} name={g.away_team} /><b>{teamShort(g.away_team)}</b></div>
                </div>
              </div>
              <div className="gtile-body">
                <div className="steps">
                  {["Official data", "Video synced", "Tracking"].map((lab, i) => (
                    <div key={lab} className={`step ${i <= step - (i === 2 ? 1 : 0) ? "done" : ""}`}><i />{lab}</div>))}
                </div>
                <div className="chips">
                  <span className={`chip ${st.cls}`}>{st.label}</span>
                  <span className="chip">{g.official_events} events</span>
                  <span className="chip">{g.possessions} possessions</span>
                  {g.tracking_frames > 0 && <span className="chip ok">{g.tracking_frames} tracked frames</span>}
                </div>
              </div>
            </Link>
          );
        })}
      </div>
    </>
  );
}

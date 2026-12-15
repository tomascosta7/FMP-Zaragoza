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

  return (
    <>
      <h1>Games</h1>
      <p className="sub">Games in the Zaragoza Universe: official play-by-play, broadcast video synced to the game clock and player tracking.</p>
      {error && <div className="card empty">Could not load games: {error}</div>}
      {games && games.length === 0 && <div className="card empty">No games yet. Add one in <Link to="/new">New game</Link>.</div>}
      <div className="grid-games">
        {games?.map((g) => {
          const st = STATUS[g.status] ?? { label: g.status, cls: "" };
          return (
            <Link key={g.game_id} to={`/games/${g.game_id}`} className="card game-card">
              <div className="meta" style={{ alignItems: "center" }}>
                <span style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  <img src={`/api/competitions/${encodeURIComponent(g.competition)}/logo`} alt="" height={22} style={{ borderRadius: 4 }}
                    onError={(e) => ((e.target as HTMLImageElement).style.display = "none")} />
                  {g.competition} · {g.date}</span><span>{g.venue}</span></div>
              <div className="matchup">
                <div className="team"><Crest teamId={g.home_team_id} name={g.home_team} />{teamShort(g.home_team)}</div>
                <div className="score">
                  <span className={g.home_score > g.away_score ? "win" : ""}>{g.home_score}</span>
                  <span style={{ color: "#bbb" }}> – </span>
                  <span className={g.away_score > g.home_score ? "win" : ""}>{g.away_score}</span>
                </div>
                <div className="team"><Crest teamId={g.away_team_id} name={g.away_team} />{teamShort(g.away_team)}</div>
              </div>
              <div className="chips">
                <span className={`chip ${st.cls}`}>{st.label}</span>
                <span className="chip">{g.official_events} events</span>
                <span className="chip">{g.possessions} possessions</span>
                {g.has_video && <span className="chip red">Video</span>}
                {g.tracking_frames > 0 && <span className="chip ok">{g.tracking_frames} tracked frames</span>}
              </div>
            </Link>
          );
        })}
      </div>
    </>
  );
}

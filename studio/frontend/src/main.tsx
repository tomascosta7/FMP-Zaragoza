import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import "./styles.css";
import "./analysis.css";
import TeamPage from "./pages/TeamPage";
import PlayerPage from "./pages/PlayerPage";
import Games from "./pages/Games";
import GameView from "./pages/GameView";
import NewGame from "./pages/NewGame";
import Labelling from "./pages/Labelling";
import Calibration from "./pages/Calibration";
import Processing from "./pages/Processing";
import Review from "./pages/Review";
import Analytics from "./pages/Analytics";

function App() {
  return (
    <BrowserRouter>
      <header className="topbar">
        <div className="brand">
          <img className="brand-crest" src="/api/analysis/crest?team=CASADEMONT%20ZARAGOZA" alt="" />
          <div>
            <div className="brand-title">Casademont Zaragoza · Match Analysis</div>
            <div className="brand-sub">Women · 2026-27 · LF Endesa & EuroLeague Women</div>
          </div>
        </div>
        <nav>
          <span className="nav-group">Analysis</span>
          <NavLink to="/" end>Zaragoza</NavLink>
          <NavLink to="/competitors">Competitors</NavLink>
          <span className="nav-sep" />
          <span className="nav-group">Tracking Studio</span>
          <NavLink to="/studio">Games</NavLink>
          <NavLink to="/new">New game</NavLink>
        </nav>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<TeamPage mode="home" />} />
          <Route path="/competitors" element={<TeamPage mode="competitors" />} />
          <Route path="/player/:lic" element={<PlayerPage />} />
          <Route path="/studio" element={<Games />} />
          <Route path="/games/:id" element={<GameView />} />
          <Route path="/new" element={<NewGame />} />
          <Route path="/label/:id" element={<Labelling />} />
          <Route path="/calibrate/:id" element={<Calibration />} />
          <Route path="/process/:id" element={<Processing />} />
          <Route path="/review/:id" element={<Review />} />
          <Route path="/analytics/:id" element={<Analytics />} />
        </Routes>
      </main>
    </BrowserRouter>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import "@fontsource/archivo/400.css";
import "@fontsource/archivo/500.css";
import "@fontsource/archivo/600.css";
import "@fontsource/archivo/700.css";
import "@fontsource/archivo/800.css";
import "@fontsource/archivo/900.css";
import "@fontsource/archivo-narrow/600.css";
import "@fontsource/archivo-narrow/700.css";
import "./styles.css";
import "./analysis.css";
import "./theme.css";
import SearchBox from "./components/SearchBox";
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

function Icon({ d }: { d: string }) {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>;
}

function App() {
  return (
    <BrowserRouter>
      <div className="app-shell">
      <aside className="side">
        <NavLink to="/" className="side-brand">
          <img src="/api/analysis/crest?team=CASADEMONT%20ZARAGOZA" alt="" />
          <div><b>Casademont<br />Zaragoza</b><small>Match analysis</small></div>
        </NavLink>
        <nav className="side-nav" aria-label="Main">
          <span className="side-group">Analysis</span>
          <NavLink to="/" end><Icon d="M3 11l9-8 9 8v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z" />Zaragoza</NavLink>
          <NavLink to="/competitors"><Icon d="M12 3l8 4v5c0 5-3.5 8-8 9-4.5-1-8-4-8-9V7z" />Scouting</NavLink>
          <span className="side-group">Tracking Studio</span>
          <NavLink to="/studio"><Icon d="M4 5h16v11H4zM8 20h8M12 16v4" />Games</NavLink>
          <NavLink to="/new"><Icon d="M12 5v14M5 12h14" />New game</NavLink>
        </nav>
        <div className="side-foot">Women · 2026–27<br />LF Endesa · EuroLeague Women</div>
      </aside>
      <div className="app-main">
        <div className="app-top"><SearchBox /></div>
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
      </div>
      </div>
    </BrowserRouter>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

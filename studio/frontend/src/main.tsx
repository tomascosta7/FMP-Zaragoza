import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import "./styles.css";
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
          <span className="brand-mark">ZTS</span>
          <div>
            <div className="brand-title">Zaragoza Tracking Studio</div>
            <div className="brand-sub">Casademont Zaragoza · Women · 2026-27</div>
          </div>
        </div>
        <nav>
          <NavLink to="/" end>Games</NavLink>
          <NavLink to="/new">New game</NavLink>
        </nav>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<Games />} />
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

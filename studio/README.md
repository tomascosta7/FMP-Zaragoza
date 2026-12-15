# Zaragoza Tracking Studio

Local web app to manage the tracking of Casademont Zaragoza (women) games: official play-by-play,
broadcast video synced to the game clock, player tracking on a 2D FIBA court.

- **Games**: every game in the Zaragoza Universe and its status.
- **Game**: broadcast video + live 2D court (tracked windows) + shot chart + play-by-play;
  click any action or shot to jump to it in the video; possession timeline.
- **New game**: pick a Zaragoza LF Endesa game and the broadcast video; the Studio downloads/builds
  the official data, syncs the video (scorebug OCR) and validates the game.

## Run (macOS, from the FMP-Zaragoza folder)

```bash
conda activate zgz-tracking
pip install flask            # first time only
python studio/backend/app.py
```
Open http://localhost:5050

## Develop the interface (optional, needs Node 20+)

```bash
cd studio/frontend
npm install
npm run dev        # http://localhost:5173 (API proxied to Flask on :5050)
npm run build      # updates studio/frontend/dist, served by Flask
```

## Architecture

- `studio/backend/app.py` — Flask API under `/api` (games, events, possessions, tracking, video
  streaming with HTTP range, import jobs) and server of the React build (same origin).
- `studio/frontend` — React + TypeScript + Vite.
- Data: `data/zaragoza_universe` (built by `src/universe/*.py`), never modified by the interface
  except through the import pipeline.
- `/api/health` and `PORT` are ready for a container deployment (Cloud Run) of the viewing part.

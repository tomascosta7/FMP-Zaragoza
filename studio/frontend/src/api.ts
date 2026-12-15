export const ZARAGOZA_ID = 1008630;

export type Game = {
  game_id: string;
  source_game_id: number;
  competition: string;
  round: string;
  date: string;
  venue: string;
  home_team_id: number;
  home_team: string;
  away_team_id: number;
  away_team: string;
  home_score: number;
  away_score: number;
  official_events: number;
  possessions: number;
  has_video: boolean;
  video_synced: boolean;
  tracking_frames: number;
  status: string;
};

export type RosterPlayer = {
  player_id: number;
  team_id: number;
  jersey: string;
  player_name: string;
  photo_url: string | null;
  starter: boolean;
  minutes: number;
};

export type GameDetail = {
  game: Game;
  row_counts: Record<string, number>;
  video: { video_id: string; duration_s: number; fps: number; source: string } | null;
  tracking_windows: { start_video_ms: number; end_video_ms: number; reason: string }[];
  roster: RosterPlayer[];
};

export type GameEvent = {
  event_id: string;
  period: number;
  game_clock: string;
  elapsed_s: number;
  video_time_ms: number | null;
  event_type: string;
  subtype: string;
  description: string;
  team_id: number | null;
  team: string | null;
  player_id: number | null;
  made: boolean | null;
  score_home: number;
  score_away: number;
  x: number | null;
  y: number | null;
};

export type Possession = {
  possession_id: string;
  period: number;
  team_id: number;
  team: string;
  start_elapsed_s: number;
  end_elapsed_s: number;
  start_type: string;
  outcome: string;
  points: number;
  start_video_ms: number | null;
  end_video_ms: number | null;
};

export type TrackPlayer = {
  track_id: number;
  team_id: number | null;
  player_id: number | null;
  x: number;
  y: number;
  speed: number | null;
  jersey?: string | null;
  role: string;
};

export type TrackFrame = { frame: number; t: number; period: number | null; clock_s: number | null; players: TrackPlayer[] };

export type FebGame = {
  game_id: number;
  round: number;
  date: string;
  home: string;
  home_id: number;
  away: string;
  away_id: number;
  home_pts: number | null;
  away_pts: number | null;
  played: boolean;
  has_feb_data: boolean;
  in_studio: boolean;
};

export type Job = {
  id: string;
  game_id: string;
  status: "queued" | "running" | "done" | "failed";
  step: number;
  steps: number;
  current?: string;
  log: { cmd: string; returncode: number; stdout: string; stderr: string }[];
};

async function get<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json() as Promise<T>;
}

export const api = {
  games: () => get<Game[]>("/api/games"),
  game: (id: string) => get<GameDetail>(`/api/games/${id}`),
  events: (id: string) => get<GameEvent[]>(`/api/games/${id}/events`),
  possessions: (id: string) => get<Possession[]>(`/api/games/${id}/possessions`),
  tracking: (id: string, start: number, end: number) =>
    get<TrackFrame[]>(`/api/games/${id}/tracking?start_ms=${start}&end_ms=${end}`),
  febGames: () => get<FebGame[]>("/api/feb/games?team=ZARAGOZA"),
  job: (id: string) => get<Job>(`/api/jobs/${id}`),
  importGame: async (feb_game_id: number, video_path: string) => {
    const r = await fetch("/api/games/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ feb_game_id, video_path }),
    });
    if (!r.ok) throw new Error(await r.text());
    return (await r.json()) as Job;
  },
  videoUrl: (id: string) => `/api/games/${id}/video`,
  crestUrl: (teamId: number) => `/api/teams/${teamId}/crest`,
};

export function teamShort(name: string): string {
  const n = name.replace("CASADEMONT ", "").replace("SPAR ", "");
  return n.charAt(0) + n.slice(1).toLowerCase();
}

export function fmtClock(s: number | null | undefined): string {
  if (s == null || Number.isNaN(s)) return "--:--";
  const v = Math.max(0, s);
  if (v < 60) return v.toFixed(1);
  const m = Math.floor(v / 60);
  const sec = Math.floor(v % 60);
  return `${m}:${sec.toString().padStart(2, "0")}`;
}

export function fmtVideo(ms: number): string {
  const s = Math.floor(ms / 1000);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  return `${h}:${m.toString().padStart(2, "0")}:${sec.toString().padStart(2, "0")}`;
}

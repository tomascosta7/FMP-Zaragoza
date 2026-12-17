// Types and fetch helper for the Analysis API (studio/backend/analysis.py).
export type Fig = { data: unknown[]; layout: Record<string, unknown> };
export type TeamRef = { team: string; name: string; crest: string };
export type Meta = {
  default_team: string;
  competitions: { name: string; source: string; logo: string; teams: TeamRef[] }[];
};
export type Kpi = { label: string; value: string; rank: number; spark: (number | null)[] };
export type TeamHeader = {
  team: string; name: string; comp: string; home: boolean; crest: string; color: string; comp_logo: string;
  chips: { label: string; value: string }[]; form: boolean[]; n_teams: number; kpis: Kpi[];
  games: { game_id: string; label: string }[];
};
export type NextGame = {
  game_id: string; opp: string; opp_name: string; opp_crest: string; home_game: boolean; round: string;
  when: string; days: number | null; phase?: string | null; opp_pos: number | null; opp_net: number | null;
  compare?: [string, string, string, boolean][];
};
export type StandingRow = {
  pos: number; team: string; name: string; crest: string; me: boolean; G: number; W: number; L: number;
  win_pct: number; diff: number; net: number; last5: string;
};
export type Home = {
  next: NextGame[]; standings_title: string; standings: StandingRow[];
  phases: { key: string; label: string }[]; phase: string | null;
};

export async function getJSON<T>(path: string, params: Record<string, string | undefined> = {}): Promise<T> {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== "") q.set(k, v); });
  const r = await fetch(`${path}${q.toString() ? "?" + q : ""}`);
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

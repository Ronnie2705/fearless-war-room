const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(
  /\/$/,
  "",
);

export type Insight = {
  n: number;
  low_confidence: boolean;
};

export type Team = Insight & {
  team_id: string;
  team_name: string;
  games: number;
  window: { start: string | null; end: string | null };
};

export type ChampionCount = Insight & {
  champion: string;
  count: number;
};

export type SelectionMetric = Insight & {
  count: number;
  share: number;
  game_ids: string[];
  window: { start: string | null; end: string | null };
};

export type SelectionCombination = SelectionMetric & {
  side: "blue" | "red";
  draft_order: "first" | "second";
};

export type SelectionGameBucket = Insight & {
  game_number: "1" | "2+";
  games: number;
  game_ids: string[];
  window: { start: string | null; end: string | null };
  drafted_first: SelectionMetric;
  blue_side: SelectionMetric;
  combinations: SelectionCombination[];
};

export type FirstSelection = Insight & {
  games: number;
  game_ids: string[];
  window: { start: string | null; end: string | null };
  drafted_first: SelectionMetric;
  blue_side: SelectionMetric;
  combinations: SelectionCombination[];
  by_game_number: SelectionGameBucket[];
  summary: string;
};

export type PlayerChampionPool = Insight & {
  champion: string;
  games: number;
  wins: number;
  win_rate: number;
  game_ids: string[];
};

export type PlayerPool = Insight & {
  player_id: string;
  player_name: string | null;
  role: string | null;
  current: boolean;
  last_game_date: string | null;
  games: number;
  game_ids: string[];
  champions: PlayerChampionPool[];
};

export type DraftReport = {
  sample: Insight & { game_count: number; series_count: number };
  window: { days: number; start: string | null; end: string | null };
  first_phase_bans: ChampionCount[];
  first_picks_when_drafting_first: ChampionCount[];
  first_selection: FirstSelection;
  player_pools: PlayerPool[];
};

export type FearlessBucket = Insight & {
  game_number: string;
  picks_analysed: number;
  pocket_picks: number;
  pocket_pick_share: number;
};

export type FearlessPlayerBucket = Insight & {
  game_number: string;
  games: number;
  avg_top5_available: number;
};

export type TopChampion = Insight & {
  champion: string;
  games: number;
};

export type FearlessPlayer = Insight & {
  player_id: string;
  player_name: string | null;
  role: string | null;
  current: boolean;
  games: number;
  top_champions: TopChampion[];
  by_game_number: FearlessPlayerBucket[];
};

export type FearlessReport = {
  team_name: string;
  window: { days?: number; start: string | null; end: string | null };
  by_game_number: FearlessBucket[];
  league_baseline: FearlessBucket[];
  players: FearlessPlayer[];
  summary: string;
};

export type DraftAction = {
  team_id: string;
  champion: string;
  role?: string;
};

export type GameDraft = {
  game_number: number;
  picks: DraftAction[];
  bans: DraftAction[];
};

export type PlayerChampion = Insight & {
  champion: string;
  status: "available" | "burned" | "banned_now" | "picked";
  burned_in_game: number | null;
  games: number;
  game_ids: string[];
  window: { days: number; start: string | null; end: string | null };
};

export type LikelyPick = PlayerChampion & {
  player_id: string;
  player_name: string;
  role: string | null;
};

export type OpponentPlayer = Insight & {
  player_id: string;
  player_name: string;
  role: string | null;
  current: boolean;
  games: number;
  comfort_left: number;
  comfort_total: number;
  top_champions: PlayerChampion[];
  likely_next_picks: LikelyPick[];
};

export type BanSuggestionPlayer = Insight & {
  player_id: string;
  player_name: string;
  role: string | null;
  comfort_before: number;
  comfort_after: number;
  games: number;
  player_games: number;
  is_thinnest_pool: boolean;
  game_ids: string[];
  window: { days: number; start: string | null; end: string | null };
};

export type BanSuggestion = Insight & {
  champion: string;
  comfort_picks_removed: number;
  games_played: number;
  game_ids: string[];
  window: { days: number; start: string | null; end: string | null };
  affected_players: BanSuggestionPlayer[];
  pocket_pick_forced: boolean;
  pocket_pick_impact_points: number | null;
};

export type SimulationReport = {
  opponent_team_name: string;
  format: "bo3" | "bo5";
  current_game_number: number;
  window: { days: number; start: string | null; end: string | null };
  evidence: { game_ids: string[] };
  burned: { champion: string; game_number: number; team_id: string }[];
  opponent_players: OpponentPlayer[];
  likely_next_picks: LikelyPick[];
  ban_suggestions: BanSuggestion[];
  summary: string;
};

export type SimulateSeriesRequest = {
  opponent_team_id: string;
  our_team_id: string;
  format: "bo3" | "bo5";
  current_game: number;
  games: GameDraft[];
};

export type WinProbabilityPick = {
  team_id: string;
  role: string;
  champion: string;
  side: "blue" | "red";
  player_id: string | null;
  player_name: string | null;
  player_resolved: boolean;
  champion_strength: number;
  champion_games: number;
  champion_wins: number;
  pocket_pick: boolean | null;
  pocket_share: number;
  n: number;
  window: { days: "all" | number; start: string | null; end: string | null };
  evidence: { game_ids: string[] };
  player_evidence: {
    n: number;
    window: { days: number; start: string | null; end: string | null };
    game_ids: string[];
  };
};

export type WinProbabilityReport = {
  p_blue: number;
  interval_80: { low: number; high: number };
  team_strength_only: number;
  draft_adjustment: number;
  pick_contributions: WinProbabilityPick[];
  feature_values: Record<string, number>;
  team_evidence: Record<string, {
    n: number;
    window: { days: "all" | number; start: string | null; end: string | null };
    game_ids: string[];
  }>;
  n: number;
  window: { days: "all" | number; start: string | null; end: string | null };
  history_window: { days: number; start: string | null; end: string | null };
  evidence: { game_ids: string[] };
  bootstrap_replicates: number;
};

export type WinProbabilityRequest = {
  blue_team_id: string;
  red_team_id: string;
  picks: { team_id: string; role: string; champion: string }[];
};

export async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, init);
  const result = await response.json().catch(() => null) as { detail?: unknown } | T | null;
  if (!response.ok) {
    const detail = result && typeof result === "object" && "detail" in result
      ? result.detail
      : null;
    throw new Error(typeof detail === "string" ? detail : `The API returned ${response.status} for ${path}.`);
  }
  return result as T;
}

export function getTeams(signal?: AbortSignal): Promise<Team[]> {
  return requestJson<Team[]>("/teams", { signal });
}

export function getOpponentReport(teamId: string, signal?: AbortSignal): Promise<DraftReport> {
  return requestJson<DraftReport>(`/opponents/${encodeURIComponent(teamId)}/report`, { signal });
}

export function getFearlessReport(teamId: string, signal?: AbortSignal): Promise<FearlessReport> {
  return requestJson<FearlessReport>(`/opponents/${encodeURIComponent(teamId)}/fearless`, { signal });
}

export function getChampions(signal?: AbortSignal): Promise<string[]> {
  return requestJson<string[]>("/champions", { signal });
}

export function simulateSeries(
  payload: SimulateSeriesRequest,
  signal?: AbortSignal,
): Promise<SimulationReport> {
  return requestJson<SimulationReport>("/series/simulate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
}

export function getWinProbability(
  payload: WinProbabilityRequest,
  signal?: AbortSignal,
): Promise<WinProbabilityReport> {
  return requestJson<WinProbabilityReport>("/winprob", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
}
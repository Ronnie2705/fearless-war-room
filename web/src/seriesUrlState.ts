import type { DraftAction, GameDraft } from "./api";

export type Cloud9Side = "blue" | "red";

export type SeriesBoardState = {
  format: "bo3" | "bo5";
  activeGame: number;
  games: GameDraft[];
};

export type RestoredSeriesState = {
  board: SeriesBoardState;
  cloud9Side: Cloud9Side;
};

export const SERIES_STATE_PARAM = "series";
export const OPPONENT_PARAM = "opponent_id";

type CompactAction = [0 | 1, string, string | null];

function encodeAction(
  action: DraftAction,
  opponentId: string,
  ourTeamId: string,
): CompactAction {
  const team = action.team_id === ourTeamId ? 0 : action.team_id === opponentId ? 1 : null;
  if (team === null) throw new Error("Series action has an unknown team ID");
  return [team, action.champion, action.role ?? null];
}

function encodeBase64Url(value: string): string {
  const bytes = new TextEncoder().encode(value);
  const binary = Array.from(bytes, (byte) => String.fromCharCode(byte)).join("");
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

function decodeBase64Url(value: string): string {
  if (value.length > 100_000 || !/^[A-Za-z0-9_-]+$/.test(value)) {
    throw new Error("Invalid series encoding");
  }
  const base64 = value.replace(/-/g, "+").replace(/_/g, "/");
  const binary = atob(base64.padEnd(Math.ceil(base64.length / 4) * 4, "="));
  const bytes = Uint8Array.from(binary, (character) => character.charCodeAt(0));
  return new TextDecoder().decode(bytes);
}

export function encodeSeriesState(
  opponentId: string,
  ourTeamId: string,
  board: SeriesBoardState,
  cloud9Side: Cloud9Side,
): string | null {
  const hasActions = board.games.some((game) => game.picks.length > 0 || game.bans.length > 0);
  if (board.format === "bo3" && board.activeGame === 1 && cloud9Side === "blue" && !hasActions) {
    return null;
  }

  const format = board.format === "bo3" ? 3 : 5;
  const payload = [
    1,
    opponentId,
    format,
    cloud9Side === "blue" ? 0 : 1,
    board.activeGame,
    board.games.map((game) => [
      game.picks.map((action) => encodeAction(action, opponentId, ourTeamId)),
      game.bans.map((action) => encodeAction(action, opponentId, ourTeamId)),
    ]),
  ];
  return encodeBase64Url(JSON.stringify(payload));
}

function decodeAction(
  value: unknown,
  opponentId: string,
  ourTeamId: string,
): DraftAction | null {
  if (
    !Array.isArray(value)
    || value.length !== 3
    || (value[0] !== 0 && value[0] !== 1)
    || typeof value[1] !== "string"
    || value[1].length === 0
    || (value[2] !== null && typeof value[2] !== "string")
  ) {
    return null;
  }
  const action: DraftAction = {
    team_id: value[0] === 0 ? ourTeamId : opponentId,
    champion: value[1],
  };
  if (value[2] !== null) action.role = value[2];
  return action;
}

export function decodeSeriesState(
  value: string | null,
  expectedOpponentId: string,
  ourTeamId: string,
): RestoredSeriesState | null {
  if (!value) return null;
  try {
    const payload: unknown = JSON.parse(decodeBase64Url(value));
    if (
      !Array.isArray(payload)
      || payload.length !== 6
      || payload[0] !== 1
      || payload[1] !== expectedOpponentId
      || (payload[2] !== 3 && payload[2] !== 5)
      || (payload[3] !== 0 && payload[3] !== 1)
      || !Number.isInteger(payload[4])
    ) {
      return null;
    }
    const gameCount = payload[2];
    const activeGame = payload[4];
    if (activeGame < 1 || activeGame > gameCount || !Array.isArray(payload[5]) || payload[5].length !== gameCount) {
      return null;
    }

    const games: GameDraft[] = [];
    for (const [index, rawGame] of payload[5].entries()) {
      if (!Array.isArray(rawGame) || rawGame.length !== 2) return null;
      const picks = rawGame[0].map((action: unknown) => decodeAction(action, expectedOpponentId, ourTeamId));
      const bans = rawGame[1].map((action: unknown) => decodeAction(action, expectedOpponentId, ourTeamId));
      if (picks.some((action: DraftAction | null) => action === null) || bans.some((action: DraftAction | null) => action === null)) {
        return null;
      }
      games.push({
        game_number: index + 1,
        picks: picks as DraftAction[],
        bans: bans as DraftAction[],
      });
    }

    return {
      board: {
        format: gameCount === 3 ? "bo3" : "bo5",
        activeGame,
        games,
      },
      cloud9Side: payload[3] === 0 ? "blue" : "red",
    };
  } catch {
    return null;
  }
}

export function restoreSeriesFromSearchParams(
  searchParams: URLSearchParams,
  opponentId: string,
  ourTeamId: string,
): RestoredSeriesState | null {
  return decodeSeriesState(searchParams.get(SERIES_STATE_PARAM), opponentId, ourTeamId);
}

export function syncSeriesSearchParams(
  current: URLSearchParams,
  opponentId: string,
  ourTeamId: string,
  board: SeriesBoardState,
  cloud9Side: Cloud9Side,
): URLSearchParams {
  const next = new URLSearchParams(current);
  next.set(OPPONENT_PARAM, opponentId);
  const encoded = encodeSeriesState(opponentId, ourTeamId, board, cloud9Side);
  if (encoded) next.set(SERIES_STATE_PARAM, encoded);
  else next.delete(SERIES_STATE_PARAM);
  return next;
}

export function selectOpponentSearchParams(current: URLSearchParams, opponentId: string): URLSearchParams {
  const next = new URLSearchParams(current);
  next.set(OPPONENT_PARAM, opponentId);
  next.delete(SERIES_STATE_PARAM);
  return next;
}

export function resetSeriesSearchParams(current: URLSearchParams, opponentId: string): URLSearchParams {
  const next = new URLSearchParams(current);
  next.set(OPPONENT_PARAM, opponentId);
  next.delete(SERIES_STATE_PARAM);
  return next;
}
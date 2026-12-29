import assert from "node:assert/strict";
import test from "node:test";
import {
  decodeSeriesState,
  encodeSeriesState,
  resetSeriesSearchParams,
  restoreSeriesFromSearchParams,
  selectOpponentSearchParams,
  syncSeriesSearchParams,
} from "../src/seriesUrlState.ts";

const OUR_TEAM_ID = "47351";
const OPPONENT_ID = "340";

function emptyBoard(format = "bo3", activeGame = 1) {
  const gameCount = format === "bo5" ? 5 : 3;
  return {
    format,
    activeGame,
    games: Array.from({ length: gameCount }, (_, index) => ({
      game_number: index + 1,
      picks: [],
      bans: [],
    })),
  };
}

test("round-trips a BO5 series, both teams, pick roles, bans, and punctuation", () => {
  const board = emptyBoard("bo5", 4);
  board.games[0].picks = [
    { team_id: OUR_TEAM_ID, champion: "K'Sante / Vel'Koz", role: "top" },
    { team_id: OPPONENT_ID, champion: "Aurelion Sol", role: "mid" },
  ];
  board.games[1].bans = [{ team_id: OPPONENT_ID, champion: "Wukong & Rakan" }];
  board.games[3].picks = [{ team_id: OPPONENT_ID, champion: "Nami", role: "support" }];

  const encoded = encodeSeriesState(OPPONENT_ID, OUR_TEAM_ID, board, "red");

  assert.match(encoded, /^[A-Za-z0-9_-]+$/);
  assert.deepEqual(decodeSeriesState(encoded, OPPONENT_ID, OUR_TEAM_ID), {
    board,
    cloud9Side: "red",
  });
});

test("round-trips blue side and picks for Cloud9 and the opponent", () => {
  const board = emptyBoard();
  board.games[0].picks = [
    { team_id: OPPONENT_ID, champion: "Azir", role: "mid" },
    { team_id: OUR_TEAM_ID, champion: "Jinx", role: "bot" },
  ];

  assert.deepEqual(
    decodeSeriesState(encodeSeriesState(OPPONENT_ID, OUR_TEAM_ID, board, "blue"), OPPONENT_ID, OUR_TEAM_ID),
    { board, cloud9Side: "blue" },
  );
});

test("rejects malformed, unsupported, and opponent-mismatched state", () => {
  const board = emptyBoard("bo5", 3);
  const encoded = encodeSeriesState(OPPONENT_ID, OUR_TEAM_ID, board, "blue");

  assert.equal(decodeSeriesState("not/base64", OPPONENT_ID, OUR_TEAM_ID), null);
  assert.equal(decodeSeriesState(encoded, "different-opponent", OUR_TEAM_ID), null);
  assert.equal(decodeSeriesState("", OPPONENT_ID, OUR_TEAM_ID), null);
});

test("sync preserves unrelated query values and restore reads the selected opponent", () => {
  const board = emptyBoard("bo5", 2);
  board.games[0].picks.push({ team_id: OUR_TEAM_ID, champion: "Jayce", role: "top" });
  const initial = new URLSearchParams("tab=draft&share=coach");
  const synced = syncSeriesSearchParams(initial, OPPONENT_ID, OUR_TEAM_ID, board, "red");

  assert.equal(synced.get("tab"), "draft");
  assert.equal(synced.get("share"), "coach");
  assert.equal(synced.get("opponent_id"), OPPONENT_ID);
  assert.deepEqual(restoreSeriesFromSearchParams(synced, OPPONENT_ID, OUR_TEAM_ID), {
    board,
    cloud9Side: "red",
  });
});

test("reset clears saved state but retains the opponent and unrelated query values", () => {
  const stateful = syncSeriesSearchParams(
    new URLSearchParams("tab=draft&opponent_id=old&series=stale"),
    OPPONENT_ID,
    OUR_TEAM_ID,
    emptyBoard("bo5", 2),
    "red",
  );
  const reset = resetSeriesSearchParams(stateful, OPPONENT_ID);

  assert.equal(reset.get("opponent_id"), OPPONENT_ID);
  assert.equal(reset.get("tab"), "draft");
  assert.equal(reset.has("series"), false);
  assert.equal(encodeSeriesState(OPPONENT_ID, OUR_TEAM_ID, emptyBoard(), "blue"), null);
});

test("changing opponents drops the old draft without discarding unrelated query values", () => {
  const current = new URLSearchParams("tab=draft&opponent_id=old&series=stale");
  const next = selectOpponentSearchParams(current, OPPONENT_ID);

  assert.equal(next.get("tab"), "draft");
  assert.equal(next.get("opponent_id"), OPPONENT_ID);
  assert.equal(next.has("series"), false);
});
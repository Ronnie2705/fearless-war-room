import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { getChampions, getWinProbability, simulateSeries } from "./api";
import type { GameDraft, SimulationReport, Team, WinProbabilityReport } from "./api";
import { BanSuggestionsPanel } from "./components/BanSuggestionsPanel";
import { BurnedPanel } from "./components/BurnedPanel";
import { SearchableSelect } from "./components/SearchableSelect";
import { SeriesPlayerCard } from "./components/SeriesPlayerCard";
import { SeriesSummaryPanel } from "./components/SeriesSummaryPanel";
import { WinProbabilityPanel } from "./components/WinProbabilityPanel";
import {
  resetSeriesSearchParams,
  restoreSeriesFromSearchParams,
  syncSeriesSearchParams,
} from "./seriesUrlState";
import type { SeriesBoardState } from "./seriesUrlState";
const OUR_TEAM_ID = "47351";

function emptyGames(count: number, previous: GameDraft[] = []): GameDraft[] {
  return Array.from({ length: count }, (_, index) => previous[index] ?? {
    game_number: index + 1,
    picks: [],
    bans: [],
  });
}

function actionKey(action: { team_id: string; champion: string }, index: number): string {
  return `${action.team_id}-${action.champion}-${index}`;
}

export function SeriesBoard({
  opponent,
  teams,
  onOpponentChange,
}: {
  opponent: Team;
  teams: Team[];
  onOpponentChange: (teamId: string) => void;
}) {
  const [searchParams, setSearchParams] = useSearchParams();
  const [initialSeries] = useState(() => restoreSeriesFromSearchParams(
    searchParams,
    opponent.team_id,
    OUR_TEAM_ID,
  ));
  const [board, setBoard] = useState<SeriesBoardState>(() => initialSeries?.board ?? ({
    format: "bo3",
    activeGame: 1,
    games: emptyGames(3),
  }));
  const [champions, setChampions] = useState<string[]>([]);
  const [championError, setChampionError] = useState<string | null>(null);
  const [entryTeamId, setEntryTeamId] = useState(OUR_TEAM_ID);
  const [entryRole, setEntryRole] = useState("unassigned");
  const [cloud9Side, setCloud9Side] = useState<"blue" | "red">(initialSeries?.cloud9Side ?? "blue");
  const [search, setSearch] = useState("");
  const [selectedChampions, setSelectedChampions] = useState<string[]>([]);
  const [suggestionsOpen, setSuggestionsOpen] = useState(false);
  const [highlightedIndex, setHighlightedIndex] = useState(-1);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const [report, setReport] = useState<SimulationReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [winProbability, setWinProbability] = useState<WinProbabilityReport | null>(null);
  const [winProbabilityLoading, setWinProbabilityLoading] = useState(false);
  const [winProbabilityError, setWinProbabilityError] = useState<string | null>(null);

  const gameCount = board.format === "bo5" ? 5 : 3;
  const currentDraft = board.games[board.activeGame - 1] ?? {
    game_number: board.activeGame,
    picks: [],
    bans: [],
  };
  const ourTeam = teams.find((team) => team.team_id === OUR_TEAM_ID);
  const burnedInDraft = useMemo(() => new Set(
    board.games
      .filter((game) => game.game_number < board.activeGame)
      .flatMap((game) => game.picks.map((pick) => pick.champion.toLocaleLowerCase())),
  ), [board]);
  const usedInCurrentGame = useMemo(() => new Set(
    [...currentDraft.picks, ...currentDraft.bans].map((action) => action.champion.toLocaleLowerCase()),
  ), [currentDraft]);
  const visibleChampions = useMemo(() => {
    const term = search.trim().toLocaleLowerCase();
    return champions
      .filter((champion) => (
        champion.toLocaleLowerCase().includes(term)
        && !burnedInDraft.has(champion.toLocaleLowerCase())
        && !usedInCurrentGame.has(champion.toLocaleLowerCase())
      ));
  }, [burnedInDraft, champions, search, usedInCurrentGame]);
  const exactChampion = champions.find(
    (champion) => champion.toLocaleLowerCase() === search.trim().toLocaleLowerCase(),
  );
  const currentChampionUsed = exactChampion
    ? usedInCurrentGame.has(exactChampion.toLocaleLowerCase())
    : false;
  const selectedIsBurned = exactChampion
    ? burnedInDraft.has(exactChampion.toLocaleLowerCase())
    : false;
  const entryAllowed = Boolean(exactChampion) && !currentChampionUsed && !selectedIsBurned;
  const availableSelectedChampions = selectedChampions.filter((champion) => {
    const key = champion.toLocaleLowerCase();
    return champions.some((available) => available.toLocaleLowerCase() === key)
      && !burnedInDraft.has(key)
      && !usedInCurrentGame.has(key);
  });
  const canAddActions = selectedChampions.length > 0
    ? availableSelectedChampions.length > 0
    : entryAllowed;

  useEffect(() => {
    const nextSearchParams = syncSeriesSearchParams(
      searchParams,
      opponent.team_id,
      OUR_TEAM_ID,
      board,
      cloud9Side,
    );
    if (nextSearchParams.toString() !== searchParams.toString()) {
      setSearchParams(nextSearchParams, { replace: true });
    }
  }, [board, cloud9Side, opponent.team_id, searchParams, setSearchParams]);

  useEffect(() => {
    setSearch("");
    setSelectedChampions([]);
    setSuggestionsOpen(false);
    setHighlightedIndex(-1);
  }, [board.activeGame]);

  useEffect(() => {
    if (suggestionsOpen && highlightedIndex >= 0) {
      optionRefs.current[highlightedIndex]?.scrollIntoView({ block: "nearest" });
    }
  }, [highlightedIndex, suggestionsOpen]);

  useEffect(() => {
    const controller = new AbortController();
    getChampions(controller.signal)
      .then(setChampions)
      .catch((reason: unknown) => {
        if (reason instanceof Error && reason.name !== "AbortError") {
          setChampionError(reason.message);
        }
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setReport(null);
    setLoading(true);
    setError(null);
    simulateSeries({
        opponent_team_id: opponent.team_id,
        our_team_id: OUR_TEAM_ID,
        format: board.format,
        current_game: board.activeGame,
        games: board.games,
      }, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setReport(result);
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted && reason instanceof Error && reason.name !== "AbortError") {
          setError(reason.message);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [board, opponent.team_id]);

  useEffect(() => {
    const controller = new AbortController();
    setWinProbability(null);
    setWinProbabilityLoading(true);
    setWinProbabilityError(null);
    getWinProbability({
      blue_team_id: cloud9Side === "blue" ? OUR_TEAM_ID : opponent.team_id,
      red_team_id: cloud9Side === "blue" ? opponent.team_id : OUR_TEAM_ID,
      picks: currentDraft.picks.map((pick) => ({
        team_id: pick.team_id,
        role: pick.role ?? "unassigned",
        champion: pick.champion,
      })),
    }, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setWinProbability(result);
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted && reason instanceof Error && reason.name !== "AbortError") {
          setWinProbabilityError(reason.message);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setWinProbabilityLoading(false);
      });
    return () => controller.abort();
  }, [board.activeGame, cloud9Side, currentDraft.picks, opponent.team_id]);

  function changeFormat(format: "bo3" | "bo5") {
    setSearch("");
    setSelectedChampions([]);
    setSuggestionsOpen(false);
    setHighlightedIndex(-1);
    setBoard((previous) => {
      const count = format === "bo5" ? 5 : 3;
      return {
        format,
        activeGame: Math.min(previous.activeGame, count),
        games: emptyGames(count, previous.games),
      };
    });
  }

  function resetSeries() {
    setBoard(() => ({
      format: "bo3",
      activeGame: 1,
      games: emptyGames(3),
    }));
    setCloud9Side("blue");
    setEntryTeamId(OUR_TEAM_ID);
    setEntryRole("unassigned");
    setSearchParams(resetSeriesSearchParams(searchParams, opponent.team_id), { replace: true });
    setSearch("");
    setSelectedChampions([]);
    setSuggestionsOpen(false);
    setHighlightedIndex(-1);
    setError(null);
    setReport(null);
  }

  function updateCurrentGame(update: (game: GameDraft) => GameDraft) {
    setBoard((previous) => ({
      ...previous,
      games: previous.games.map((game, index) => (
        index === previous.activeGame - 1 ? update(game) : game
      )),
    }));
  }

  function addAction(kind: "picks" | "bans") {
    const championsToAdd = selectedChampions.length > 0
      ? availableSelectedChampions
      : entryAllowed && exactChampion
        ? [exactChampion]
        : [];
    if (championsToAdd.length === 0 || (kind === "picks" && selectedChampions.length === 0 && selectedIsBurned)) return;
    updateCurrentGame((game) => ({
      ...game,
      [kind]: [
        ...game[kind],
        ...championsToAdd.map((champion) => ({
          team_id: entryTeamId,
          champion,
          ...(kind === "picks" ? { role: entryRole } : {}),
        })),
      ],
    }));
    setSearch("");
    setSelectedChampions([]);
    setSuggestionsOpen(false);
    setHighlightedIndex(-1);
  }

  function toggleChampion(champion: string) {
    setSelectedChampions((previous) => previous.includes(champion)
      ? previous.filter((selected) => selected !== champion)
      : [...previous, champion]);
    setSuggestionsOpen(true);
  }

  function handleChampionSearchKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown" && visibleChampions.length > 0) {
      event.preventDefault();
      setSuggestionsOpen(true);
      setHighlightedIndex((previous) => previous < 0 ? 0 : (previous + 1) % visibleChampions.length);
    } else if (event.key === "ArrowUp" && visibleChampions.length > 0) {
      event.preventDefault();
      setSuggestionsOpen(true);
      setHighlightedIndex((previous) => previous < 0 ? visibleChampions.length - 1 : (previous + visibleChampions.length - 1) % visibleChampions.length);
    } else if (event.key === "Enter" && suggestionsOpen && visibleChampions.length > 0) {
      event.preventDefault();
      toggleChampion(visibleChampions[highlightedIndex >= 0 && highlightedIndex < visibleChampions.length ? highlightedIndex : 0]);
    } else if (event.key === "Escape" && suggestionsOpen) {
      event.preventDefault();
      setSuggestionsOpen(false);
      setHighlightedIndex(-1);
    }
  }

  function removeAction(kind: "picks" | "bans", actionIndex: number) {
    updateCurrentGame((game) => ({
      ...game,
      [kind]: game[kind].filter((_, index) => index !== actionIndex),
    }));
  }

  function removeSelectedChampion(champion: string) {
    setSelectedChampions((previous) => previous.filter((selected) => selected !== champion));
  }

  const currentActions = [
    ...currentDraft.picks.map((action, index) => ({ action, kind: "picks" as const, index })),
    ...currentDraft.bans.map((action, index) => ({ action, kind: "bans" as const, index })),
  ];

  return (
    <div className="series-board">
      <section className="series-controls panel">
        <div className="series-controls-heading">
          <div>
            <span className="section-kicker">SERIES PREPARATION</span>
            <h2>Series draft board</h2>
          </div>
          <SearchableSelect
            label="OPPONENT"
            onChange={onOpponentChange}
            options={teams
              .filter((team) => team.team_id !== OUR_TEAM_ID)
              .map((team) => ({ value: team.team_id, label: team.team_name }))}
            value={opponent.team_id}
          />
        </div>
        <p className="panel-description">
          Plan a Fearless series: champions picked in an earlier game cannot be picked by either team again.
        </p>
        <div className="series-format-row">
          <span>FORMAT</span>
          <div className="format-switch" aria-label="Series format">
            {(["bo3", "bo5"] as const).map((format) => (
              <button
                className={board.format === format ? "selected" : ""}
                key={format}
                onClick={() => changeFormat(format)}
                type="button"
              >
                {format.toUpperCase()}
              </button>
            ))}
          </div>
          <span className="series-our-team">
            You: {ourTeam?.team_name ?? "Cloud9 Kia"} <small>team ID {OUR_TEAM_ID}</small>
          </span>
        </div>
        <div className="series-game-tabs" role="tablist" aria-label="Series games">
          {Array.from({ length: gameCount }, (_, index) => index + 1).map((gameNumber) => (
            <button
              aria-selected={board.activeGame === gameNumber}
              className={board.activeGame === gameNumber ? "active" : ""}
              key={gameNumber}
              onClick={() => setBoard((previous) => ({ ...previous, activeGame: gameNumber }))}
              role="tab"
              type="button"
            >
              Game {gameNumber}
            </button>
          ))}
        </div>
        <div className="series-game-actions">
          <button
            className="series-action-button"
            disabled={board.activeGame >= gameCount}
            onClick={() => setBoard((previous) => ({ ...previous, activeGame: previous.activeGame + 1 }))}
            type="button"
          >
            Next game
          </button>
          <button className="series-reset-button" onClick={resetSeries} type="button">Reset series</button>
        </div>
      </section>

      <SeriesSummaryPanel report={report} />
      <WinProbabilityPanel
        cloud9Side={cloud9Side}
        error={winProbabilityError}
        loading={winProbabilityLoading}
        onSideChange={setCloud9Side}
        opponentName={opponent.team_name}
        ourTeamId={OUR_TEAM_ID}
        ourTeamName={ourTeam?.team_name ?? "Cloud9 Kia"}
        report={winProbability}
      />
      <BanSuggestionsPanel report={report} />
      <BurnedPanel report={report} currentGame={board.activeGame} />

      <section className="panel series-entry-panel">
        <div className="panel-heading">
          <div><span className="panel-icon entry-icon">＋</span><h2>Game {board.activeGame} draft</h2></div>
          <span className="panel-caption">Series entries are saved in this link</span>
        </div>
        <div className="series-entry-controls">
          <SearchableSelect
            label="TEAM"
            onChange={setEntryTeamId}
            options={[
              { value: OUR_TEAM_ID, label: ourTeam?.team_name ?? "Cloud9 Kia" },
              { value: opponent.team_id, label: opponent.team_name },
            ]}
            value={entryTeamId}
          />
          <div className="series-role-select">
            <label htmlFor="series-pick-role">PICK ROLE</label>
            <select id="series-pick-role" onChange={(event) => setEntryRole(event.target.value)} value={entryRole}>
              <option value="unassigned">Unassigned</option>
              <option value="top">Top</option>
              <option value="jungle">Jungle</option>
              <option value="mid">Mid</option>
              <option value="bot">Bot</option>
              <option value="support">Support</option>
            </select>
          </div>
          <div className="series-champion-search">
            <label htmlFor="series-champion-input">CHAMPION</label>
            {selectedChampions.length > 0 ? (
              <div aria-label="Selected champions" className="series-champion-selection">
                <span className="series-selection-count">{selectedChampions.length} selected</span>
                {selectedChampions.map((champion) => (
                  <span className="series-champion-chip" key={champion}>
                    {champion}
                    <button
                      aria-label={`Remove ${champion} from selection`}
                      onClick={() => removeSelectedChampion(champion)}
                      onPointerDown={(event) => event.preventDefault()}
                      type="button"
                    >
                      ×
                    </button>
                  </span>
                ))}
              </div>
            ) : null}
            <div className="series-champion-input-wrap">
              <input
                aria-activedescendant={suggestionsOpen && highlightedIndex >= 0 && highlightedIndex < visibleChampions.length ? `series-champion-option-${highlightedIndex}` : undefined}
                aria-autocomplete="list"
                aria-controls="series-champion-options"
                aria-expanded={suggestionsOpen}
                autoComplete="off"
                id="series-champion-input"
                onBlur={() => {
                  setSuggestionsOpen(false);
                  setHighlightedIndex(-1);
                }}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setHighlightedIndex(-1);
                  setSuggestionsOpen(true);
                }}
                onClick={() => setSuggestionsOpen(true)}
                onFocus={() => setSuggestionsOpen(true)}
                onKeyDown={handleChampionSearchKeyDown}
                placeholder="Search champions..."
                role="combobox"
                value={search}
              />
              {suggestionsOpen && (
                <div className="series-champion-options">
                  <div aria-label="Available champions" aria-multiselectable="true" className="series-champion-options-list" id="series-champion-options" role="listbox">
                    {visibleChampions.map((champion, index) => (
                      <button
                        aria-selected={selectedChampions.includes(champion)}
                        className={`${highlightedIndex === index ? "highlighted" : ""}${selectedChampions.includes(champion) ? " selected" : ""}`}
                        id={`series-champion-option-${index}`}
                        key={champion}
                        onClick={() => toggleChampion(champion)}
                        onMouseEnter={() => setHighlightedIndex(index)}
                        onPointerDown={(event) => event.preventDefault()}
                        ref={(element) => { optionRefs.current[index] = element; }}
                        role="option"
                        tabIndex={-1}
                        type="button"
                      >
                        <span>{champion}</span>
                        {selectedChampions.includes(champion) ? <span aria-hidden="true">✓</span> : null}
                      </button>
                    ))}
                  </div>
                  {visibleChampions.length === 0 && <p className="series-champion-no-results" role="status">No available champions match.</p>}
                </div>
              )}
            </div>
          </div>
          <button
            className="series-action-button pick-action"
            disabled={!canAddActions || (selectedChampions.length === 0 && selectedIsBurned)}
            onClick={() => addAction("picks")}
            type="button"
          >
            Add pick
          </button>
          <button
            className="series-action-button ban-action"
            disabled={!canAddActions}
            onClick={() => addAction("bans")}
            type="button"
          >
            Add ban
          </button>
        </div>
        {championError ? (
          <div className="series-inline-error" role="alert">{championError}</div>
        ) : null}
        {selectedIsBurned ? (
          <p className="series-hint">That champion was picked earlier and is unavailable for another pick.</p>
        ) : null}
        {currentActions.length ? (
          <div className="series-action-list">
            {currentActions.map(({ action, kind, index }) => (
              <div className={`series-action-row ${kind === "picks" ? "is-pick" : "is-ban"}`} key={actionKey(action, index)}>
                <span className="series-action-type">{kind === "picks" ? "PICK" : "BAN"}</span>
                <strong>{action.champion}</strong>
                <span>
                  {action.team_id === OUR_TEAM_ID ? (ourTeam?.team_name ?? "Cloud9 Kia") : opponent.team_name}
                  {kind === "picks" ? ` · ${action.role === "unassigned" ? "role unassigned" : action.role ?? "role unassigned"}` : ""}
                </span>
                <button aria-label={`Remove ${action.champion}`} onClick={() => removeAction(kind, index)} type="button">Remove</button>
              </div>
            ))}
          </div>
        ) : (
          <p className="series-empty-note">Use champion search to record picks and bans for this game.</p>
        )}
      </section>

      {loading ? <p className="series-status-note">Updating the series read…</p> : null}
      {error ? <div className="error-panel" role="alert"><strong>Couldn’t update the series board</strong><span>{error}</span></div> : null}

      <section className="series-players-section">
        <div className="section-heading-row">
          <div>
            <span className="section-kicker">CURRENT ROSTER · LAST 180 DAYS</span>
            <h2>Comfort left & likely next picks</h2>
          </div>
          <p>Each dot is one known top-five comfort champion. A grey outline means unavailable; an empty dash means no champion history is recorded for that slot.</p>
        </div>
        {report?.opponent_players.length ? (
          <div className="series-role-grid">
            {report.opponent_players.map((player) => <SeriesPlayerCard key={player.player_id} player={player} />)}
          </div>
        ) : report ? (
          <div className="empty-state">No current-roster player histories are available in the last 180 days.</div>
        ) : loading ? (
          <div className="empty-state">Waiting for the series report…</div>
        ) : null}
        {report ? (
          <p className="series-footnote">
            Evidence spans {report.window.days} days; n counts the games in each player or champion sample.
            Low sample means fewer than 5 observations.
          </p>
        ) : null}
      </section>
    </div>
  );
}
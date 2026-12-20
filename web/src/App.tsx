import { useEffect, useMemo, useState } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { TooltipProps } from "recharts";
import { SeriesBoard } from "./SeriesBoard";
import { requestJson } from "./api";
import { DraftBoard } from "./pages/DraftBoard";
import { OpponentPage } from "./pages/OpponentPage";
import { TeamPicker } from "./pages/TeamPicker";

type Insight = {
  n: number;
  low_confidence: boolean;
};

type Team = Insight & {
  team_id: string;
  team_name: string;
  games: number;
  window: { start: string | null; end: string | null };
};

type ChampionCount = Insight & {
  champion: string;
  count: number;
};

type SelectionMetric = Insight & {
  count: number;
  share: number;
  game_ids: string[];
  window: { start: string | null; end: string | null };
};

type SelectionCombination = SelectionMetric & {
  side: "blue" | "red";
  draft_order: "first" | "second";
};

type SelectionGameBucket = Insight & {
  game_number: "1" | "2+";
  games: number;
  game_ids: string[];
  window: { start: string | null; end: string | null };
  drafted_first: SelectionMetric;
  blue_side: SelectionMetric;
  combinations: SelectionCombination[];
};

type FirstSelection = Insight & {
  games: number;
  game_ids: string[];
  window: { start: string | null; end: string | null };
  drafted_first: SelectionMetric;
  blue_side: SelectionMetric;
  combinations: SelectionCombination[];
  by_game_number: SelectionGameBucket[];
  summary: string;
};

type PlayerChampionPool = Insight & {
  champion: string;
  games: number;
  wins: number;
  win_rate: number;
  game_ids: string[];
};

type PlayerPool = Insight & {
  player_id: string;
  player_name: string | null;
  role: string | null;
  current: boolean;
  last_game_date: string | null;
  games: number;
  game_ids: string[];
  champions: PlayerChampionPool[];
};

type DraftReport = {
  sample: Insight & { game_count: number; series_count: number };
  window: { days: number; start: string | null; end: string | null };
  first_phase_bans: ChampionCount[];
  first_picks_when_drafting_first: ChampionCount[];
  first_selection: FirstSelection;
  player_pools: PlayerPool[];
};

type FearlessBucket = Insight & {
  game_number: string;
  picks_analysed: number;
  pocket_picks: number;
  pocket_pick_share: number;
};

type FearlessPlayerBucket = Insight & {
  game_number: string;
  games: number;
  avg_top5_available: number;
};

type TopChampion = Insight & {
  champion: string;
  games: number;
};

type FearlessPlayer = Insight & {
  player_id: string;
  player_name: string | null;
  role: string | null;
  current: boolean;
  games: number;
  top_champions: TopChampion[];
  by_game_number: FearlessPlayerBucket[];
};

type FearlessReport = {
  team_name: string;
  window: { days?: number; start: string | null; end: string | null };
  by_game_number: FearlessBucket[];
  league_baseline: FearlessBucket[];
  players: FearlessPlayer[];
  summary: string;
};

type Tab = "tendencies" | "fearless" | "series";

async function getJson<T>(path: string): Promise<T> {
  return requestJson<T>(path);
}

function formatPercent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

function formatDate(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value.length === 10 ? `${value}T12:00:00` : value);
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat("en", { month: "short", day: "numeric", year: "numeric" }).format(
        date,
      );
}

function displayRole(role: string | null): string {
  if (!role) return "Unassigned role";
  return role.replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function ConfidenceTag({ low }: { low: boolean }) {
  return low ? <span className="confidence-tag">low sample</span> : null;
}

function SampleText({ n, low }: { n: number; low: boolean }) {
  return (
    <span className="sample-text">
      n = {n} {n === 1 ? "game" : "games"}
      <ConfidenceTag low={low} />
    </span>
  );
}

function EmptyState({ children }: { children: string }) {
  return <div className="empty-state">{children}</div>;
}

function LegacyApp() {
  const [teams, setTeams] = useState<Team[]>([]);
  const [search, setSearch] = useState("");
  const [selectedTeam, setSelectedTeam] = useState<Team | null>(null);
  const [activeTab, setActiveTab] = useState<Tab>(() => {
    const saved = window.localStorage.getItem("fearless-active-tab");
    return saved === "fearless" || saved === "series" ? saved : "tendencies";
  });
  const [report, setReport] = useState<DraftReport | null>(null);
  const [fearless, setFearless] = useState<FearlessReport | null>(null);
  const [teamsLoading, setTeamsLoading] = useState(true);
  const [reportLoading, setReportLoading] = useState(false);
  const [teamsError, setTeamsError] = useState<string | null>(null);
  const [reportError, setReportError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getJson<Team[]>("/teams")
      .then((result) => {
        if (!cancelled) {
          setTeams(result);
          const savedTeamId = window.localStorage.getItem("fearless-selected-team");
          const savedTeam = result.find((team) => team.team_id === savedTeamId);
          if (savedTeam) setSelectedTeam(savedTeam);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setTeamsError(error instanceof Error ? error.message : "Unable to load teams.");
        }
      })
      .finally(() => {
        if (!cancelled) setTeamsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    window.localStorage.setItem("fearless-active-tab", activeTab);
  }, [activeTab]);

  useEffect(() => {
    if (!selectedTeam) return;
    let cancelled = false;
    setReportLoading(true);
    setReportError(null);
    setReport(null);
    setFearless(null);
    const teamId = encodeURIComponent(selectedTeam.team_id);
    Promise.all([
      getJson<DraftReport>(`/opponents/${teamId}/report`),
      getJson<FearlessReport>(`/opponents/${teamId}/fearless`),
    ])
      .then(([draftReport, fearlessReport]) => {
        if (!cancelled) {
          setReport(draftReport);
          setFearless(fearlessReport);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setReportError(error instanceof Error ? error.message : "Unable to load this report.");
        }
      })
      .finally(() => {
        if (!cancelled) setReportLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedTeam]);

  const matchingTeams = useMemo(() => {
    const term = search.trim().toLocaleLowerCase();
    return teams.filter((team) => team.team_name.toLocaleLowerCase().includes(term));
  }, [search, teams]);

  function chooseTeam(team: Team) {
    setActiveTab("tendencies");
    setSelectedTeam(team);
    window.localStorage.setItem("fearless-selected-team", team.team_id);
  }

  function returnToTeams() {
    setSelectedTeam(null);
    window.localStorage.removeItem("fearless-selected-team");
    setActiveTab("tendencies");
    setReport(null);
    setFearless(null);
    setReportError(null);
  }

  const activeWindow = activeTab === "fearless" ? fearless?.window : report?.window;
  const activeWindowDays = activeTab === "fearless"
    ? fearless?.window.days ?? 365
    : report?.window.days ?? 180;

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="#home" onClick={returnToTeams} aria-label="Fearless War Room home">
          <span className="brand-mark">C9</span>
          <span className="brand-copy">
            <strong>FEARLESS</strong>
            <span>WAR ROOM</span>
          </span>
        </a>
        <div className="topbar-right">
          <span className="live-dot" />
          <span>Draft intelligence</span>
        </div>
      </header>

      {!selectedTeam ? (
        <section className="team-picker page-width" id="home">
          <div className="eyebrow"><span>01</span> SCOUTING BOARD</div>
          <h1>Know who you’re<br /><em>up against.</em></h1>
          <p className="intro-copy">
            Choose a team to explore their draft habits and what happens to their comfort picks
            as a series goes on.
          </p>
          <label className="search-box">
            <span className="search-icon" aria-hidden="true">⌕</span>
            <span className="sr-only">Search teams</span>
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search teams..."
              type="search"
            />
            <span className="search-hint">{matchingTeams.length} teams</span>
          </label>

          {teamsLoading ? (
            <EmptyState>Loading teams from the scouting database…</EmptyState>
          ) : teamsError ? (
            <div className="error-panel" role="alert">
              <strong>Couldn’t reach the API</strong>
              <span>{teamsError} Start the API and try again.</span>
            </div>
          ) : matchingTeams.length === 0 ? (
            <EmptyState>
              {teams.length === 0
                ? "No teams are available yet. Check that the data has been ingested."
                : "No teams match that search."}
            </EmptyState>
          ) : (
            <div className="team-grid">
              {matchingTeams.map((team, index) => (
                <button className="team-card" key={team.team_id} onClick={() => chooseTeam(team)}>
                  <span className="team-card-number">{String(index + 1).padStart(2, "0")}</span>
                  <span className="team-card-name">{team.team_name}</span>
                  <span className="team-card-meta">
                    <span>{team.games} games</span>
                    <ConfidenceTag low={team.low_confidence} />
                  </span>
                  <span className="team-card-arrow" aria-hidden="true">↗</span>
                </button>
              ))}
            </div>
          )}
          <div className="picker-footnote">Recent match history · Evidence attached to every insight</div>
        </section>
      ) : (
        <section className="opponent-page page-width">
          <button className="back-link" onClick={returnToTeams}>← All teams</button>
          <div className="opponent-heading">
            <div>
              <div className="eyebrow"><span>SCOUTING</span> / OPPONENT PROFILE</div>
              <h1>{selectedTeam.team_name}</h1>
              <p className="intro-copy compact-copy">
                Evidence from recent matches. Counts show how many games support each insight.
              </p>
            </div>
            {activeTab !== "series" ? <div className="window-card">
              <span>ANALYSIS WINDOW</span>
              <strong>{activeWindowDays} days</strong>
              <small>{formatDate(activeWindow?.start ?? selectedTeam.window.start)} — {formatDate(activeWindow?.end ?? selectedTeam.window.end)}</small>
              {activeTab === "tendencies" ? (
                <SampleText n={report?.sample.n ?? selectedTeam.n} low={report?.sample.low_confidence ?? selectedTeam.low_confidence} />
              ) : (
                <span className="window-sample-note">Samples shown for each game and player</span>
              )}
            </div> : null}
          </div>

          <div className="tabs" role="tablist" aria-label={`${selectedTeam.team_name} report sections`}>
            <button
              className={`tab-button ${activeTab === "tendencies" ? "active" : ""}`}
              onClick={() => setActiveTab("tendencies")}
              role="tab"
              aria-selected={activeTab === "tendencies"}
            >
              <span className="tab-index">01</span> Draft tendencies
            </button>
            <button
              className={`tab-button ${activeTab === "fearless" ? "active" : ""}`}
              onClick={() => setActiveTab("fearless")}
              role="tab"
              aria-selected={activeTab === "fearless"}
            >
              <span className="tab-index">02</span> Fearless
            </button>
            <button
              className={`tab-button ${activeTab === "series" ? "active" : ""}`}
              onClick={() => setActiveTab("series")}
              role="tab"
              aria-selected={activeTab === "series"}
            >
              <span className="tab-index">03</span> Series draft board
            </button>
          </div>

          {activeTab === "series" ? (
            <SeriesBoard
              key={selectedTeam.team_id}
              opponent={selectedTeam}
              teams={teams}
              onOpponentChange={(teamId) => {
                const team = teams.find((item) => item.team_id === teamId);
                if (!team) return;
                setSelectedTeam(team);
                window.localStorage.setItem("fearless-selected-team", team.team_id);
              }}
            />
          ) : reportLoading ? (
            <EmptyState>Building the opponent report…</EmptyState>
          ) : reportError ? (
            <div className="error-panel" role="alert">
              <strong>Couldn’t load the opponent report</strong>
              <span>{reportError}</span>
            </div>
          ) : activeTab === "tendencies" && report ? (
            <DraftTendencies report={report} />
          ) : activeTab === "fearless" && fearless ? (
            <FearlessView report={fearless} />
          ) : null}
        </section>
      )}
      <footer className="page-footer">
        <span>FEARLESS WAR ROOM</span>
        <span>Numbers are backed by match samples · Roles are inferred from match data</span>
      </footer>
    </main>
  );
}

function DraftTendencies({ report }: { report: DraftReport }) {
  const maxBanCount = Math.max(1, ...report.first_phase_bans.map((ban) => ban.count));
  const currentPlayers = report.player_pools.filter((player) => player.current);
  const formerPlayers = report.player_pools.filter((player) => !player.current);
  const playerCard = (player: PlayerPool) => (
    <section className="role-card player-pool-card" key={player.player_id}>
      <div className="role-card-heading">
        <span className="role-marker" />
        <div className="player-pool-heading">
          <h3>{player.player_name ?? player.player_id}</h3>
          <span>{displayRole(player.role)} · {player.games} games · n={player.n}</span>
        </div>
        <ConfidenceTag low={player.low_confidence} />
        <span className="role-champion-total">{player.champions.length} champions</span>
      </div>
      {!player.current && (
        <p className="pool-last-game">Last played {formatDate(player.last_game_date)}</p>
      )}
      <div className="pool-list">
        {player.champions.map((pool) => (
          <div className="pool-row" key={pool.champion}>
            <div className="pool-champion"><strong>{pool.champion}</strong></div>
            <div className="pool-metrics">
              <span>{pool.games} games <small>n={pool.n}</small></span>
              <span>{formatPercent(pool.win_rate)} win rate <small>n={pool.n}</small></span>
              <ConfidenceTag low={pool.low_confidence} />
            </div>
          </div>
        ))}
      </div>
    </section>
  );

  return (
    <div className="report-content">
      <div className="section-intro">
        <span className="section-kicker">THEIR OPENING MOVES</span>
        <p>These are the champions they most often remove early and prioritize when they get first pick.</p>
      </div>
      <div className="draft-grid">
        <section className="panel ban-panel">
          <div className="panel-heading">
            <div><span className="panel-icon ban-icon">−</span><h2>First-phase bans</h2></div>
            <span className="panel-caption">Bans 1–6</span>
          </div>
          {report.first_phase_bans.length === 0 ? (
            <EmptyState>No first-phase bans in this sample.</EmptyState>
          ) : (
            <div className="ban-list">
              {report.first_phase_bans.map((ban) => (
                <div className="ban-row" key={ban.champion}>
                  <span className="ban-champion">{ban.champion}</span>
                  <div className="ban-track" aria-label={`${ban.champion}: ${ban.count} bans`}>
                    <span style={{ width: `${Math.max(3, (ban.count / maxBanCount) * 100)}%` }} />
                  </div>
                  <span className="ban-count">
                    <strong>{ban.count}</strong> of {report.sample.game_count}
                    <small>games · n={ban.n}<ConfidenceTag low={ban.low_confidence} /></small>
                  </span>
                </div>
              ))}
            </div>
          )}
          <p className="panel-note">A high count means this champion is often removed before play begins.</p>
        </section>

        <section className="panel first-pick-panel">
          <div className="panel-heading">
            <div><span className="panel-icon pick-icon">↗</span><h2>First picks (when they draft first)</h2></div>
            <span className="panel-caption">Opening pick</span>
          </div>
          <p className="panel-description">These are their most frequent opening picks when they had the first draft turn, whether they played blue or red.</p>
          {report.first_picks_when_drafting_first.length === 0 ? (
            <EmptyState>No first picks when drafting first in this sample.</EmptyState>
          ) : (
            <div className="first-pick-list">
              {report.first_picks_when_drafting_first.map((pick, index) => (
                <div className="first-pick-item" key={pick.champion}>
                  <span className="rank">{String(index + 1).padStart(2, "0")}</span>
                  <strong>{pick.champion}</strong>
                  <span className="pick-count">{pick.count} picks · n={pick.n}</span>
                  <ConfidenceTag low={pick.low_confidence} />
                </div>
              ))}
            </div>
          )}
          <section className="selection-habits-card">
            <div className="selection-habits-heading">
              <h3>First Selection habits</h3>
              <span>{report.first_selection.games} games · n={report.first_selection.n}<ConfidenceTag low={report.first_selection.low_confidence} /></span>
            </div>
            <p>{report.first_selection.summary}</p>
            <div className="selection-combination-grid">
              {report.first_selection.combinations.map((combination) => (
                <div className="selection-combination" key={`${combination.side}-${combination.draft_order}`}>
                  <span>{combination.side} side · {combination.draft_order} pick</span>
                  <strong>{combination.count} {combination.count === 1 ? "game" : "games"}</strong>
                  <small>n={combination.n}<ConfidenceTag low={combination.low_confidence} /></small>
                </div>
              ))}
            </div>
          </section>
        </section>
      </div>

      <section className="pool-section">
        <div className="section-heading-row">
          <div>
            <span className="section-kicker">PLAYER COMFORT PICKS</span>
            <h2>Champion pools by player</h2>
          </div>
          <p>Games and win rates are shown for each player’s champion.</p>
        </div>
        {report.player_pools.length === 0 ? (
          <EmptyState>No player champion pools were reported for this sample.</EmptyState>
        ) : (
          <>
            {currentPlayers.length > 0 ? (
              <div className="role-grid">{currentPlayers.map(playerCard)}</div>
            ) : (
              <EmptyState>No current-roster player champion pools were reported for this sample.</EmptyState>
            )}
            {formerPlayers.length > 0 && (
              <details className="former-players">
                <summary>Former players</summary>
                <div className="role-grid">{formerPlayers.map(playerCard)}</div>
              </details>
            )}
          </>
        )}
      </section>
    </div>
  );
}

type FearlessChartDatum = {
  game_number: string;
  team: number | null;
  league: number | null;
  teamN: number;
  leagueN: number;
  teamLow: boolean;
  leagueLow: boolean;
};

function PocketTooltip({
  active,
  payload,
}: TooltipProps<number, string>) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload as FearlessChartDatum;
  return (
    <div className="chart-tooltip">
      <strong>Game {row.game_number}</strong>
      <span className="tooltip-team">Team: {row.team === null ? "—" : formatPercent(row.team)} <small>n={row.teamN}</small><ConfidenceTag low={row.teamLow} /></span>
      <span className="tooltip-league">League: {row.league === null ? "—" : formatPercent(row.league)} <small>n={row.leagueN}</small><ConfidenceTag low={row.leagueLow} /></span>
    </div>
  );
}

function FearlessView({ report }: { report: FearlessReport }) {
  const chartData: FearlessChartDatum[] = report.by_game_number.map((bucket) => {
    const league = report.league_baseline.find((item) => item.game_number === bucket.game_number);
    return {
      game_number: bucket.game_number,
      team: bucket.n ? bucket.pocket_pick_share : null,
      league: league?.n ? league.pocket_pick_share : null,
      teamN: bucket.n,
      leagueN: league?.n ?? 0,
      teamLow: bucket.low_confidence,
      leagueLow: league?.low_confidence ?? true,
    };
  });

  return (
    <div className="report-content fearless-content">
      <section className="summary-callout">
        <span className="section-kicker">THE SERIES STORY</span>
        <p>{report.summary}</p>
        <span className="summary-explainer">A pocket pick is a champion a player rarely uses, but may bring out for a surprise.</span>
      </section>

      <section className="panel chart-panel">
        <div className="panel-heading chart-heading">
          <div><span className="panel-icon chart-icon">⌁</span><h2>Pocket picks across a series</h2></div>
          <span className="panel-caption">Share of picks</span>
        </div>
        <p className="panel-description">See whether their surprise picks become more or less common as earlier games burn champions for both teams.</p>
        {chartData.length === 0 ? (
          <EmptyState>No game-by-game Fearless data is available.</EmptyState>
        ) : (
          <>
            <div className="chart-legend">
              <span><i className="legend-dot team-line" /> {report.team_name}</span>
              <span><i className="legend-dot league-line" /> League baseline</span>
            </div>
            <div className="chart-wrap">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData} margin={{ top: 14, right: 18, left: 0, bottom: 4 }}>
                  <CartesianGrid stroke="#27303b" strokeDasharray="3 5" vertical={false} />
                  <XAxis dataKey="game_number" tick={{ fill: "#8793a1", fontSize: 13 }} axisLine={{ stroke: "#39424e" }} tickLine={false} />
                  <YAxis
                    domain={[0, 1]}
                    ticks={[0, 0.25, 0.5, 0.75, 1]}
                    tickFormatter={(value: number) => `${Math.round(value * 100)}%`}
                    tick={{ fill: "#8793a1", fontSize: 12 }}
                    axisLine={false}
                    tickLine={false}
                    width={46}
                  />
                  <ReferenceLine y={0} stroke="#39424e" />
                  <Tooltip content={<PocketTooltip />} />
                  <Line type="monotone" dataKey="team" name="Team" stroke="#64e2c2" strokeWidth={3} dot={{ r: 5, fill: "#64e2c2", stroke: "#0e141b", strokeWidth: 2 }} activeDot={{ r: 7 }} connectNulls />
                  <Line type="monotone" dataKey="league" name="League baseline" stroke="#8d82ff" strokeWidth={2} strokeDasharray="6 5" dot={{ r: 4, fill: "#8d82ff", stroke: "#0e141b", strokeWidth: 2 }} activeDot={{ r: 6 }} connectNulls />
                </LineChart>
              </ResponsiveContainer>
            </div>
            <div className="chart-samples" aria-label="Pocket pick share and sample sizes by game">
              {chartData.map((item) => (
                <div className="chart-sample-row" key={item.game_number}>
                  <strong>Game {item.game_number}</strong>
                  <span className="team-line-text">Team {item.team === null ? "—" : formatPercent(item.team)} · n={item.teamN}<ConfidenceTag low={item.teamLow} /></span>
                  <span className="league-line-text">League {item.league === null ? "—" : formatPercent(item.league)} · n={item.leagueN}<ConfidenceTag low={item.leagueLow} /></span>
                </div>
              ))}
            </div>
          </>
        )}
        <p className="panel-note">Low sample means fewer than 5 observations. Treat those comparisons as early signals, not certainties.</p>
      </section>

      <section className="player-fearless-section">
        <div className="section-heading-row">
          <div>
            <span className="section-kicker">COMFORT PICKS BURNED</span>
            <h2>What each player has left</h2>
          </div>
          <p>Each dot represents one of their top five champions. Filled dots round the average number still available across sampled games.</p>
        </div>
        {report.players.length === 0 ? (
          <EmptyState>No player availability data is available.</EmptyState>
        ) : (
          <div className="player-table-wrap">
            <div className="player-table-head">
              <span>PLAYER & TOP CHAMPIONS</span>
              <span>AVAILABLE BY GAME <small>filled = available</small></span>
            </div>
            {report.players.map((player) => (
              <FearlessPlayerRow key={player.player_id} player={player} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function FearlessPlayerRow({ player }: { player: FearlessPlayer }) {
  return (
    <article className="player-row">
      <div className="player-profile">
        <div className="player-name-line">
          <strong>{player.player_name ?? player.player_id}</strong>
          <ConfidenceTag low={player.low_confidence} />
        </div>
        <span className="player-role">{displayRole(player.role)} · {player.games} games · n={player.n}</span>
        <div className="top-champions">
          {player.top_champions.map((champion) => (
            <span className="champion-chip" key={champion.champion}>
              {champion.champion} <small>{champion.games} games · n={champion.n}</small>
              <ConfidenceTag low={champion.low_confidence} />
            </span>
          ))}
        </div>
      </div>
      <div className="availability-grid">
        {player.by_game_number.map((bucket) => {
          const filled = Math.max(0, Math.min(5, Math.round(bucket.avg_top5_available)));
          return (
            <div className="availability-cell" key={bucket.game_number}>
              <span className="availability-game">Game {bucket.game_number}</span>
              <span className="availability-dots" title={bucket.n ? `Average ${bucket.avg_top5_available.toFixed(1)} of 5 champions available across ${bucket.n} games` : "No games in this sample"}>
                {Array.from({ length: 5 }, (_, index) => (
                  <i className={index < filled ? "filled" : ""} key={index} />
                ))}
              </span>
              <span className="availability-count">{bucket.n ? `${bucket.avg_top5_available.toFixed(1)} / 5 avg` : "No data"} · n={bucket.n}</span>
              <ConfidenceTag low={bucket.low_confidence} />
            </div>
          );
        })}
      </div>
    </article>
  );
}

function App() {
  void LegacyApp;
  return (
    <BrowserRouter>
      <main className="app-shell">
        <header className="topbar">
          <Link className="brand" to="/" aria-label="Fearless War Room home">
            <span className="brand-mark">C9</span>
            <span className="brand-copy">
              <strong>FEARLESS</strong>
              <span>WAR ROOM</span>
            </span>
          </Link>
          <div className="topbar-right">
            <span className="live-dot" />
            <span>Draft intelligence</span>
          </div>
        </header>
        <Routes>
          <Route path="/" element={<TeamPicker />} />
          <Route path="/teams/:id" element={<OpponentPage />} />
          <Route path="/draft" element={<DraftBoard />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        <footer className="page-footer">
          <span>FEARLESS WAR ROOM</span>
          <span>Numbers are backed by match samples · Roles are inferred from match data</span>
        </footer>
      </main>
    </BrowserRouter>
  );
}

export default App;
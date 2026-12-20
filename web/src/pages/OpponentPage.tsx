import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getFearlessReport, getOpponentReport, getTeams } from "../api";
import type { DraftReport, FearlessReport, Team } from "../api";
import { SampleText } from "../components/ConfidenceTag";
import { EmptyState } from "../components/EmptyState";
import { FearlessChartPanel } from "../components/FearlessChartPanel";
import { FearlessPlayersPanel } from "../components/FearlessPlayersPanel";
import { FirstPhaseBansPanel } from "../components/FirstPhaseBansPanel";
import { FirstPicksPanel } from "../components/FirstPicksPanel";
import { PlayerPoolsPanel } from "../components/PlayerPoolsPanel";
import { formatDate } from "../components/format";

type Tab = "tendencies" | "fearless";
const OUR_TEAM_ID = "47351";

export function OpponentPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const [team, setTeam] = useState<Team | null>(null);
  const [report, setReport] = useState<DraftReport | null>(null);
  const [fearless, setFearless] = useState<FearlessReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<Tab>(() => {
    return window.localStorage.getItem("fearless-active-tab") === "fearless" ? "fearless" : "tendencies";
  });

  useEffect(() => {
    window.localStorage.setItem("fearless-active-tab", activeTab);
  }, [activeTab]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    Promise.all([
      getTeams(controller.signal),
      getOpponentReport(id, controller.signal),
      getFearlessReport(id, controller.signal),
    ])
      .then(([teams, draftReport, fearlessReport]) => {
        setTeam(teams.find((item) => item.team_id === id) ?? null);
        setReport(draftReport);
        setFearless(fearlessReport);
      })
      .catch((reason: unknown) => {
        if (reason instanceof Error && reason.name !== "AbortError") setError(reason.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [id]);

  const activeWindow = activeTab === "fearless" ? fearless?.window : report?.window;
  const activeWindowDays = activeTab === "fearless" ? fearless?.window.days ?? 365 : report?.window.days ?? 180;

  return (
    <section className="opponent-page page-width">
      <button className="back-link" onClick={() => navigate("/")} type="button">← All teams</button>
      {loading ? (
        <EmptyState>Building the opponent report…</EmptyState>
      ) : error ? (
        <div className="error-panel" role="alert">
          <strong>Couldn’t load the opponent report</strong>
          <span>{error}</span>
        </div>
      ) : team && report && fearless ? (
        <>
          <div className="opponent-heading">
            <div>
              <div className="eyebrow"><span>SCOUTING</span> / OPPONENT PROFILE</div>
              <h1>{team.team_name}</h1>
              <p className="intro-copy compact-copy">
                Evidence from recent matches. Counts show how many games support each insight.
              </p>
            </div>
            <div className="window-card">
              <span>ANALYSIS WINDOW</span>
              <strong>{activeWindowDays} days</strong>
              <small>{formatDate(activeWindow?.start ?? team.window.start)} — {formatDate(activeWindow?.end ?? team.window.end)}</small>
              {activeTab === "tendencies" ? (
                <SampleText n={report.sample.n} low={report.sample.low_confidence} />
              ) : (
                <span className="window-sample-note">Samples shown for each game and player</span>
              )}
            </div>
          </div>
          <div className="tabs" role="tablist" aria-label={`${team.team_name} report sections`}>
            <button
              className={`tab-button ${activeTab === "tendencies" ? "active" : ""}`}
              onClick={() => setActiveTab("tendencies")}
              role="tab"
              aria-selected={activeTab === "tendencies"}
              type="button"
            >
              <span className="tab-index">01</span> Draft tendencies
            </button>
            <button
              className={`tab-button ${activeTab === "fearless" ? "active" : ""}`}
              onClick={() => setActiveTab("fearless")}
              role="tab"
              aria-selected={activeTab === "fearless"}
              type="button"
            >
              <span className="tab-index">02</span> Fearless
            </button>
            {team.team_id !== OUR_TEAM_ID ? (
              <Link className="tab-button simulate-link" to={`/draft?opponent_id=${encodeURIComponent(team.team_id)}`}>
                <span className="tab-index">↗</span> Simulate a series vs {team.team_name}
              </Link>
            ) : null}
          </div>
          {activeTab === "tendencies" ? (
            <div className="report-content">
              <div className="section-intro">
                <span className="section-kicker">THEIR OPENING MOVES</span>
                <p>These are the champions they most often remove early and prioritize when they get first pick.</p>
              </div>
              <div className="draft-grid">
                <FirstPhaseBansPanel report={report} />
                <FirstPicksPanel report={report} />
              </div>
              <PlayerPoolsPanel players={report.player_pools} />
            </div>
          ) : (
            <div className="report-content fearless-content">
              <section className="summary-callout">
                <span className="section-kicker">THE SERIES STORY</span>
                <p>{fearless.summary}</p>
                <span className="summary-explainer">A pocket pick is a champion a player rarely uses, but may bring out for a surprise.</span>
              </section>
              <FearlessChartPanel report={fearless} />
              <FearlessPlayersPanel report={fearless} />
            </div>
          )}
        </>
      ) : (
        <EmptyState>This team is not available in the scouting data.</EmptyState>
      )}
    </section>
  );
}
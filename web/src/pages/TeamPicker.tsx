import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { getTeams } from "../api";
import type { Team } from "../api";
import { ConfidenceTag } from "../components/ConfidenceTag";
import { EmptyState } from "../components/EmptyState";

export function TeamPicker() {
  const [teams, setTeams] = useState<Team[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    getTeams(controller.signal)
      .then(setTeams)
      .catch((reason: unknown) => {
        if (reason instanceof Error && reason.name !== "AbortError") setError(reason.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, []);

  const matchingTeams = useMemo(() => {
    const term = search.trim().toLocaleLowerCase();
    return teams.filter((team) => team.team_name.toLocaleLowerCase().includes(term));
  }, [search, teams]);

  return (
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
      {loading ? (
        <EmptyState>Loading teams from the scouting database…</EmptyState>
      ) : error ? (
        <div className="error-panel" role="alert">
          <strong>Couldn’t reach the API</strong>
          <span>{error} Start the API and try again.</span>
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
            <Link className="team-card" key={team.team_id} to={`/teams/${encodeURIComponent(team.team_id)}`}>
              <span className="team-card-number">{String(index + 1).padStart(2, "0")}</span>
              <span className="team-card-name">{team.team_name}</span>
              <span className="team-card-meta">
                <span>{team.games} games</span>
                <ConfidenceTag low={team.low_confidence} />
              </span>
              <span className="team-card-arrow" aria-hidden="true">↗</span>
            </Link>
          ))}
        </div>
      )}
      <div className="picker-footnote">Recent match history · Evidence attached to every insight</div>
    </section>
  );
}
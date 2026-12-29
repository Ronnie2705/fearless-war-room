import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { getTeams } from "../api";
import type { Team } from "../api";
import { EmptyState } from "../components/EmptyState";
import { SearchableSelect } from "../components/SearchableSelect";
import { SeriesBoard } from "../SeriesBoard";
import { selectOpponentSearchParams } from "../seriesUrlState";

const OUR_TEAM_ID = "47351";

export function DraftBoard() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [teams, setTeams] = useState<Team[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const requestedOpponentId = searchParams.get("opponent_id");
  const opponent = teams.find((team) => team.team_id === requestedOpponentId && team.team_id !== OUR_TEAM_ID)
    ?? null;
  const opponentOptions = teams
    .filter((team) => team.team_id !== OUR_TEAM_ID)
    .map((team) => ({ value: team.team_id, label: team.team_name }));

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

  function chooseOpponent(teamId: string) {
    setSearchParams(selectOpponentSearchParams(searchParams, teamId));
  }

  if (loading) return <section className="page-width"><EmptyState>Loading teams for the series board…</EmptyState></section>;
  if (error) return <section className="page-width"><div className="error-panel" role="alert"><strong>Couldn’t load the series board</strong><span>{error}</span></div></section>;
  if (!opponent) {
    return (
      <section className="page-width draft-board-page">
        <div className="series-controls panel">
          <div className="series-controls-heading">
            <div>
              <span className="section-kicker">SERIES PREPARATION</span>
              <h2>Series draft board</h2>
            </div>
            <SearchableSelect
              label="OPPONENT"
              onChange={chooseOpponent}
              options={opponentOptions}
              value=""
            />
          </div>
          <EmptyState>Pick an opponent to start</EmptyState>
        </div>
      </section>
    );
  }

  return (
    <section className="page-width draft-board-page">
      <SeriesBoard
        key={opponent.team_id}
        opponent={opponent}
        teams={teams}
        onOpponentChange={chooseOpponent}
      />
    </section>
  );
}
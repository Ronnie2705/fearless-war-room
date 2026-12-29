import type { SimulationReport } from "../api";
import { ConfidenceTag } from "./ConfidenceTag";
import { displayRole } from "./format";

export function BanSuggestionsPanel({ report }: { report: SimulationReport | null }) {
  if (!report) return null;

  return (
    <section className="panel ban-suggestions-panel">
      <div className="panel-heading">
        <div>
          <span className="panel-icon ban-icon">−</span>
          <h2>Ban suggestions</h2>
        </div>
        <span className="panel-caption">Game {report.current_game_number} · top 3 by comfort impact</span>
      </div>
      <p className="panel-description">
        These bans remove the most available comfort champions from the current roster.
      </p>
      {report.ban_suggestions.length ? (
        <div className="ban-suggestion-list">
          {report.ban_suggestions.map((suggestion, index) => (
            <article className="ban-suggestion" key={suggestion.champion}>
              <div className="ban-suggestion-heading">
                <strong><span>0{index + 1}</span>{suggestion.champion}</strong>
                <div>
                  <span>
                    removes {suggestion.comfort_picks_removed} comfort {suggestion.comfort_picks_removed === 1 ? "pick" : "picks"}
                  </span>
                  {suggestion.pocket_pick_forced ? (
                    <strong className="ban-pocket-impact">Pocket-pick estimate: ~-1.6 pts for them</strong>
                  ) : null}
                </div>
              </div>
              <div className="ban-suggestion-players">
                {suggestion.affected_players.map((player) => (
                  <div className="ban-suggestion-player" key={player.player_id}>
                    <div>
                      <strong>{player.player_name}: {player.comfort_before} → {player.comfort_after} comfort picks</strong>
                      <span>{displayRole(player.role)} · {player.is_thinnest_pool ? "thinnest pool" : "reduces their comfort pool"}</span>
                    </div>
                    <small>
                      {player.games} of {player.player_games} games · n={player.n}
                      <ConfidenceTag low={player.low_confidence} />
                    </small>
                  </div>
                ))}
              </div>
              <div className="ban-suggestion-evidence">
                n={suggestion.n} evidence games
                <ConfidenceTag low={suggestion.low_confidence} />
              </div>
            </article>
          ))}
        </div>
      ) : (
        <p className="series-empty-note">No available top-five comfort champions can be banned right now.</p>
      )}
    </section>
  );
}
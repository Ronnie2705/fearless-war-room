import type { OpponentPlayer } from "../api";
import { ConfidenceTag } from "./ConfidenceTag";
import { displayRole } from "./format";

export function SeriesPlayerCard({ player }: { player: OpponentPlayer }) {
  const hasUnavailableComfortPick = player.top_champions.some(
    (champion) => champion.status !== "available",
  );

  return (
    <article className="series-player-card">
      <div className="series-player-heading">
        <div>
          <span className="section-kicker">{displayRole(player.role)}</span>
          <h3>{player.player_name}</h3>
        </div>
        <ConfidenceTag low={player.low_confidence} />
      </div>
      <div className="comfort-meter-line">
        <strong>{player.comfort_left} / {player.comfort_total}</strong>
        <span>comfort picks left · n={player.n} games</span>
      </div>
      <div className="comfort-dots" aria-label={`${player.comfort_left} of ${player.comfort_total} known comfort picks available`}>
        {Array.from({ length: 5 }, (_, index) => {
          const champion = player.top_champions[index];
          const statusClass = champion?.status === "banned_now" ? "banned" : champion?.status;
          return (
            <span
              className={champion ? `comfort-dot ${statusClass}` : "comfort-dot unknown"}
              key={champion?.champion ?? `unknown-${index}`}
              title={champion
                ? `${champion.champion}: ${champion.status}${champion.burned_in_game ? ` in Game ${champion.burned_in_game}` : ""}`
                : "No champion history for this comfort slot"}
            />
          );
        })}
      </div>
      <div className="series-pool-list">
        {player.top_champions.map((champion) => (
          <div className="series-pool-row" key={champion.champion}>
            <span>{champion.champion}</span>
            <span className={`series-status ${champion.status === "banned_now" ? "banned" : champion.status}`}>
              {champion.status === "burned"
                ? `burned G${champion.burned_in_game}`
                : champion.status === "banned_now" ? "banned now" : champion.status}
            </span>
            <small>{champion.games} games · n={champion.n}<ConfidenceTag low={champion.low_confidence} /></small>
          </div>
        ))}
      </div>
      {hasUnavailableComfortPick && (
        <>
          <div className="likely-picks-heading">LIKELY NEXT PICKS</div>
          {player.likely_next_picks.length ? (
            <div className="likely-picks-list">
              {player.likely_next_picks.map((pick) => (
                <div className="likely-pick-row" key={pick.champion}>
                  <strong>{pick.champion}</strong>
                  <span>{pick.games} games · n={pick.n}<ConfidenceTag low={pick.low_confidence} /></span>
                </div>
              ))}
            </div>
          ) : (
            <p className="series-empty-note compact-empty">No unburned, unbanned champion history remains for this player.</p>
          )}
        </>
      )}
    </article>
  );
}
import type { FearlessPlayer, FearlessReport } from "../api";
import { ConfidenceTag } from "./ConfidenceTag";
import { EmptyState } from "./EmptyState";
import { displayRole } from "./format";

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
                {Array.from({ length: 5 }, (_, index) => <i className={index < filled ? "filled" : ""} key={index} />)}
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

export function FearlessPlayersPanel({ report }: { report: FearlessReport }) {
  return (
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
          {report.players.map((player) => <FearlessPlayerRow key={player.player_id} player={player} />)}
        </div>
      )}
    </section>
  );
}
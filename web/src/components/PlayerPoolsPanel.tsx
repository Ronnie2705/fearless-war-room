import type { PlayerPool } from "../api";
import { ConfidenceTag } from "./ConfidenceTag";
import { EmptyState } from "./EmptyState";
import { displayRole, formatDate, formatPercent } from "./format";

function PlayerPoolCard({ player }: { player: PlayerPool }) {
  return (
    <section className="role-card player-pool-card">
      <div className="role-card-heading">
        <span className="role-marker" />
        <div className="player-pool-heading">
          <h3>{player.player_name ?? player.player_id}</h3>
          <span>{displayRole(player.role)} · {player.games} games · n={player.n}</span>
        </div>
        <ConfidenceTag low={player.low_confidence} />
        <span className="role-champion-total">{player.champions.length} champions</span>
      </div>
      {!player.current && <p className="pool-last-game">Last played {formatDate(player.last_game_date)}</p>}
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
}

export function PlayerPoolsPanel({ players }: { players: PlayerPool[] }) {
  const currentPlayers = players.filter((player) => player.current);
  const formerPlayers = players.filter((player) => !player.current);

  return (
    <section className="pool-section">
      <div className="section-heading-row">
        <div>
          <span className="section-kicker">PLAYER COMFORT PICKS</span>
          <h2>Champion pools by player</h2>
        </div>
        <p>Games and win rates are shown for each player’s champion.</p>
      </div>
      {players.length === 0 ? (
        <EmptyState>No player champion pools were reported for this sample.</EmptyState>
      ) : (
        <>
          {currentPlayers.length > 0 ? (
            <div className="role-grid">{currentPlayers.map((player) => <PlayerPoolCard key={player.player_id} player={player} />)}</div>
          ) : (
            <EmptyState>No current-roster player champion pools were reported for this sample.</EmptyState>
          )}
          {formerPlayers.length > 0 && (
            <details className="former-players">
              <summary>Former players</summary>
              <div className="role-grid">{formerPlayers.map((player) => <PlayerPoolCard key={player.player_id} player={player} />)}</div>
            </details>
          )}
        </>
      )}
    </section>
  );
}
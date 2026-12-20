import type { DraftReport } from "../api";
import { ConfidenceTag } from "./ConfidenceTag";
import { EmptyState } from "./EmptyState";

export function FirstPhaseBansPanel({ report }: { report: DraftReport }) {
  const maxBanCount = Math.max(1, ...report.first_phase_bans.map((ban) => ban.count));

  return (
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
  );
}
import type { DraftReport } from "../api";
import { ConfidenceTag } from "./ConfidenceTag";
import { EmptyState } from "./EmptyState";

export function FirstPicksPanel({ report }: { report: DraftReport }) {
  return (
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
  );
}
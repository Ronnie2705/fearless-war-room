import type { SimulationReport } from "../api";

export function BurnedPanel({ report, currentGame }: { report: SimulationReport | null; currentGame: number }) {
  return (
    <section className="panel burned-panel">
      <div className="panel-heading">
        <div><span className="panel-icon burned-icon">↘</span><h2>Burned</h2></div>
        <span className="panel-caption">Picked earlier by either team</span>
      </div>
      {report?.burned.length ? (
        <div className="burned-strip">
          {report.burned.map((item) => (
            <span className="burned-chip" key={`${item.champion}-${item.game_number}`}>
              <strong>{item.champion}</strong><small>G{item.game_number}</small>
            </span>
          ))}
        </div>
      ) : (
        <p className="series-empty-note">No champions have been burned before Game {currentGame}.</p>
      )}
    </section>
  );
}
import type { SimulationReport } from "../api";
import { formatDate } from "./format";

export function SeriesSummaryPanel({ report }: { report: SimulationReport | null }) {
  return (
    <section className="summary-callout series-summary">
      <span className="section-kicker">SERIES READ</span>
      <p>{report?.summary ?? "Add draft actions to see how this matchup changes across the series."}</p>
      <span className="summary-explainer">
        {report
          ? `Opponent history: ${report.window.days} days · n=${report.evidence.game_ids.length} evidence games · ${formatDate(report.window.start)} — ${formatDate(report.window.end)}`
          : "Recommendations use the opponent’s current roster and recent champion history."}
      </span>
    </section>
  );
}
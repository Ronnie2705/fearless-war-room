import type { WinProbabilityReport } from "../api";

type Side = "blue" | "red";

export function WinProbabilityPanel({
  report,
  loading,
  error,
  cloud9Side,
  onSideChange,
  ourTeamId,
  ourTeamName,
  opponentName,
}: {
  report: WinProbabilityReport | null;
  loading: boolean;
  error: string | null;
  cloud9Side: Side;
  onSideChange: (side: Side) => void;
  ourTeamId: string;
  ourTeamName: string;
  opponentName: string;
}) {
  const c9IsBlue = cloud9Side === "blue";
  const estimate = report
    ? c9IsBlue ? report.p_blue : 1 - report.p_blue
    : null;
  const teamStrength = report
    ? c9IsBlue ? report.team_strength_only : 1 - report.team_strength_only
    : null;
  const range = report
    ? c9IsBlue
      ? report.interval_80
      : { low: 1 - report.interval_80.high, high: 1 - report.interval_80.low }
    : null;
  const draftAdjustment = estimate !== null && teamStrength !== null
    ? (estimate - teamStrength) * 100
    : null;

  function percent(value: number) {
    return `${(value * 100).toFixed(1)}%`;
  }

  return (
    <section className="panel winprob-panel" aria-labelledby="winprob-title">
      <div className="winprob-heading">
        <div>
          <span className="section-kicker">DRAFT ESTIMATE</span>
          <h2 id="winprob-title">Win chance</h2>
        </div>
        <div className="winprob-side-control">
          <span>Cloud9 side</span>
          <div className="format-switch" aria-label="Cloud9 side">
            {(["blue", "red"] as const).map((side) => (
              <button
                aria-pressed={cloud9Side === side}
                className={cloud9Side === side ? "selected" : ""}
                key={side}
                onClick={() => onSideChange(side)}
                type="button"
              >
                {side.toUpperCase()}
              </button>
            ))}
          </div>
        </div>
      </div>
      {report && estimate !== null && range ? (
        <>
          <div className="winprob-main">
            <strong>{percent(estimate)}</strong>
            <span>estimate for Cloud9</span>
          </div>
          <p className="winprob-range">80% range: {percent(range.low)}–{percent(range.high)}</p>
          <p className="winprob-breakdown">
            Team strength: {percent(teamStrength ?? 0)} | Draft: {draftAdjustment! >= 0 ? "+" : ""}{draftAdjustment!.toFixed(1)} pts
          </p>
          <p className="winprob-explainer">
            Champion strength compares historical win rates with 50%, pulling small samples toward 50%. A pocket pick means that player used the champion once or less in the last 180 days. The range reflects {report.bootstrap_replicates} game-resampled refits; it is uncertainty, not a guarantee.
          </p>
          {report.pick_contributions.length ? (
            <ul className="winprob-picks">
              {report.pick_contributions.map((pick, index) => {
                const teamName = pick.team_id === ourTeamId ? ourTeamName : opponentName;
                const pocketText = pick.pocket_pick === null
                  ? "pocket history unknown; league average used"
                  : pick.pocket_pick ? "pocket pick" : "repeat-used pick";
                const strength = pick.champion_strength;
                return (
                  <li key={`${pick.team_id}-${pick.role}-${pick.champion}-${index}`}>
                    <strong>{teamName} · {pick.role === "unassigned" ? "role unassigned" : pick.role} · {pick.champion}</strong>
                    <span>Champion strength {strength >= 0 ? "+" : ""}{strength.toFixed(2)} · {pocketText}</span>
                    <small>
                      Evidence: champion n={pick.n} games; player-history n={pick.player_evidence.n} games
                      {pick.player_resolved ? ` · ${pick.player_name ?? pick.player_id}` : " · no single current-roster player matched this role"}
                    </small>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="series-empty-note winprob-empty">No picks yet. Unfilled slots use neutral league-average values.</p>
          )}
          <p className="winprob-evidence">n={report.n} model games · {report.window.start?.slice(0, 10) ?? "unknown"} — {report.window.end?.slice(0, 10) ?? "unknown"}</p>
        </>
      ) : (
        <>
          <div className="winprob-main"><strong>—</strong><span>{loading ? "estimating…" : "estimate unavailable"}</span></div>
          <p className="winprob-range">80% range: —</p>
          <p className="winprob-breakdown">Team strength: — | Draft: —</p>
          <p className="winprob-explainer">
            {error ?? (loading ? "The estimate is being calculated." : "The model estimate is not available.")}
          </p>
        </>
      )}
    </section>
  );
}
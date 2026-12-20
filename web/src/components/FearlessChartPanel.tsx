import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { TooltipProps } from "recharts";
import type { FearlessBucket, FearlessReport } from "../api";
import { ConfidenceTag } from "./ConfidenceTag";
import { EmptyState } from "./EmptyState";
import { formatPercent } from "./format";

type FearlessChartDatum = {
  game_number: string;
  team: number | null;
  league: number | null;
  teamN: number;
  leagueN: number;
  teamLow: boolean;
  leagueLow: boolean;
};

function PocketTooltip({ active, payload }: TooltipProps<number, string>) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload as FearlessChartDatum;
  return (
    <div className="chart-tooltip">
      <strong>Game {row.game_number}</strong>
      <span className="tooltip-team">Team: {row.team === null ? "—" : formatPercent(row.team)} <small>n={row.teamN}</small><ConfidenceTag low={row.teamLow} /></span>
      <span className="tooltip-league">League: {row.league === null ? "—" : formatPercent(row.league)} <small>n={row.leagueN}</small><ConfidenceTag low={row.leagueLow} /></span>
    </div>
  );
}

function chartRows(report: FearlessReport): FearlessChartDatum[] {
  return report.by_game_number.map((bucket: FearlessBucket) => {
    const league = report.league_baseline.find((item) => item.game_number === bucket.game_number);
    return {
      game_number: bucket.game_number,
      team: bucket.n ? bucket.pocket_pick_share : null,
      league: league?.n ? league.pocket_pick_share : null,
      teamN: bucket.n,
      leagueN: league?.n ?? 0,
      teamLow: bucket.low_confidence,
      leagueLow: league?.low_confidence ?? true,
    };
  });
}

export function FearlessChartPanel({ report }: { report: FearlessReport }) {
  const data = chartRows(report);

  return (
    <section className="panel chart-panel">
      <div className="panel-heading chart-heading">
        <div><span className="panel-icon chart-icon">⌁</span><h2>Pocket picks across a series</h2></div>
        <span className="panel-caption">Share of picks</span>
      </div>
      <p className="panel-description">See whether their surprise picks become more or less common as earlier games burn champions for both teams.</p>
      {data.length === 0 ? (
        <EmptyState>No game-by-game Fearless data is available.</EmptyState>
      ) : (
        <>
          <div className="chart-legend">
            <span><i className="legend-dot team-line" /> {report.team_name}</span>
            <span><i className="legend-dot league-line" /> League baseline</span>
          </div>
          <div className="chart-wrap">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data} margin={{ top: 14, right: 18, left: 0, bottom: 4 }}>
                <CartesianGrid stroke="#27303b" strokeDasharray="3 5" vertical={false} />
                <XAxis dataKey="game_number" tick={{ fill: "#8793a1", fontSize: 13 }} axisLine={{ stroke: "#39424e" }} tickLine={false} />
                <YAxis domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tickFormatter={(value: number) => `${Math.round(value * 100)}%`} tick={{ fill: "#8793a1", fontSize: 12 }} axisLine={false} tickLine={false} width={46} />
                <ReferenceLine y={0} stroke="#39424e" />
                <Tooltip content={<PocketTooltip />} />
                <Line type="monotone" dataKey="team" name="Team" stroke="#64e2c2" strokeWidth={3} dot={{ r: 5, fill: "#64e2c2", stroke: "#0e141b", strokeWidth: 2 }} activeDot={{ r: 7 }} connectNulls />
                <Line type="monotone" dataKey="league" name="League baseline" stroke="#8d82ff" strokeWidth={2} strokeDasharray="6 5" dot={{ r: 4, fill: "#8d82ff", stroke: "#0e141b", strokeWidth: 2 }} activeDot={{ r: 6 }} connectNulls />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <div className="chart-samples" aria-label="Pocket pick share and sample sizes by game">
            {data.map((item) => (
              <div className="chart-sample-row" key={item.game_number}>
                <strong>Game {item.game_number}</strong>
                <span className="team-line-text">Team {item.team === null ? "—" : formatPercent(item.team)} · n={item.teamN}<ConfidenceTag low={item.teamLow} /></span>
                <span className="league-line-text">League {item.league === null ? "—" : formatPercent(item.league)} · n={item.leagueN}<ConfidenceTag low={item.leagueLow} /></span>
              </div>
            ))}
          </div>
        </>
      )}
      <p className="panel-note">Low sample means fewer than 5 observations. Treat those comparisons as early signals, not certainties.</p>
    </section>
  );
}
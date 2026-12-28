import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Breakdown } from "./api";
import { AXIS, colors } from "./chartStyle";

export function DifficultyChart({ breakdown }: { breakdown: Breakdown }) {
  const { solved_by_rating: solved, solved_unrated: unrated } = breakdown;

  // Add the ratings in between that have no solved problem, so that gaps are visible.
  const counts = new Map(solved.map((item) => [item.rating, item.solved]));
  const bars = [];
  if (solved.length > 0) {
    const last = solved[solved.length - 1].rating;
    for (let rating = solved[0].rating; rating <= last; rating += 100) {
      bars.push({ rating, solved: counts.get(rating) ?? 0 });
    }
  }

  return (
    <section className="card full">
      <h2>Solved by difficulty</h2>
      <p className="muted">
        Different problems solved, by problem rating.
        {unrated > 0 && ` ${unrated} more without a rating.`}
      </p>
      {bars.length > 0 && (
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={bars} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke={colors.grid} />
            <XAxis dataKey="rating" minTickGap={8} {...AXIS} />
            <YAxis width={36} allowDecimals={false} {...AXIS} />
            <Tooltip
              isAnimationActive={false}
              cursor={{ fill: colors.grid, opacity: 0.5 }}
              content={({ active, payload }) =>
                active && payload?.length ? (
                  <div className="tooltip">
                    <strong>{payload[0].payload.solved}</strong> solved
                    <br />
                    Rated {payload[0].payload.rating}
                  </div>
                ) : null
              }
            />
            <Bar
              dataKey="solved"
              fill={colors.line}
              maxBarSize={24}
              radius={[4, 4, 0, 0]}
              isAnimationActive={false}
            />
          </BarChart>
        </ResponsiveContainer>
      )}
    </section>
  );
}

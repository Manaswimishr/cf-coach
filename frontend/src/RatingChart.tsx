import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { RatingPoint } from "./api";
import { AXIS, colors } from "./chartStyle";

type Point = { time: number; rating: number; change: number; contest: number };

const formatMonth = (time: number) =>
  new Date(time).toLocaleDateString("en", { month: "short", year: "numeric" });

export function RatingChart({ history }: { history: RatingPoint[] }) {
  if (history.length === 0) {
    return (
      <section className="card wide">
        <h2>Rating history</h2>
        <p className="muted">No rated contests yet.</p>
      </section>
    );
  }

  const points: Point[] = history.map((point) => ({
    time: new Date(point.updated_at).getTime(),
    rating: point.new_rating,
    change: point.new_rating - point.old_rating,
    contest: point.contest_id,
  }));

  return (
    <section className="card wide">
      <h2>Rating history</h2>
      <p className="muted">Rating after each rated contest</p>
      <ResponsiveContainer width="100%" height={250}>
        <LineChart data={points} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke={colors.grid} />
          {/* A number axis, so that a long break between contests also looks long. */}
          <XAxis
            dataKey="time"
            type="number"
            domain={["dataMin", "dataMax"]}
            tickFormatter={formatMonth}
            minTickGap={40}
            {...AXIS}
          />
          <YAxis
            width={44}
            domain={[
              (min: number) => Math.floor(min / 100) * 100,
              (max: number) => Math.ceil(max / 100) * 100,
            ]}
            {...AXIS}
          />
          <Tooltip
            isAnimationActive={false}
            cursor={{ stroke: colors.axis }}
            content={({ active, payload }) =>
              active && payload?.length ? <RatingTooltip point={payload[0].payload} /> : null
            }
          />
          <Line
            dataKey="rating"
            type="linear"
            stroke={colors.line}
            strokeWidth={2}
            // Dots would touch each other in a long history.
            dot={points.length <= 30 ? { r: 4, fill: colors.line, stroke: "white", strokeWidth: 2 } : false}
            activeDot={{ r: 6 }}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </section>
  );
}

function RatingTooltip({ point }: { point: Point }) {
  const sign = point.change >= 0 ? "+" : "";
  return (
    <div className="tooltip">
      <strong>{point.rating}</strong> ({sign}
      {point.change})
      <br />
      Contest {point.contest}, {new Date(point.time).toLocaleDateString()}
    </div>
  );
}

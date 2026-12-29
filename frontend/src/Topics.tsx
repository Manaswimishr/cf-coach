import {
  Bar,
  BarChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Topic, TopicLabel } from "./api";
import { AXIS, colors } from "./chartStyle";

const LABELS: Record<TopicLabel, string> = {
  focus: "Focus area",
  strength: "Strength",
  other: "–",
  not_enough_data: "Not enough data",
};

const BAR_COLORS = {
  focus: colors.focus,
  strength: colors.strength,
  other: colors.neutral,
  not_enough_data: colors.neutral, // never drawn: these topics have no score
};

const percent = (value: number) => `${Math.round(value * 100)}%`;
const signed = (value: number) => `${value > 0 ? "+" : ""}${value.toFixed(2)}`;

export function Topics({ topics, rated }: { topics: Topic[]; rated: boolean }) {
  const scored = topics.filter((topic) => topic.score !== null);
  return (
    <section className="card full">
      <h2>Topics</h2>
      {scored.length > 0 ? (
        <>
          <Highlights topics={scored} />
          <TopicChart topics={scored} />
        </>
      ) : (
        <p className="muted">
          {rated
            ? "No topic has 5 attempted problems with a rating yet."
            : "Focus areas and strengths appear after the first rated contest."}
        </p>
      )}
      <p className="muted scroll-hint">Swipe the table sideways for all columns.</p>
      <TopicTable topics={topics} />
    </section>
  );
}

/** The topics are sorted from the lowest score to the highest. */
function Highlights({ topics }: { topics: Topic[] }) {
  const names = (label: TopicLabel) =>
    topics.filter((topic) => topic.label === label).map((topic) => topic.tag);
  const groups = [
    { title: "Focus areas", color: colors.focus, tags: names("focus") },
    { title: "Strengths", color: colors.strength, tags: names("strength").reverse() },
  ];
  return (
    <dl className="highlights">
      {groups.map(({ title, color, tags }) => (
        <div key={title} style={{ borderColor: color }}>
          <dt>{title}</dt>
          <dd>{tags.join(", ") || "None right now"}</dd>
        </div>
      ))}
    </dl>
  );
}

function TopicChart({ topics }: { topics: Topic[] }) {
  const bars = topics.map((topic) => ({ ...topic, fill: BAR_COLORS[topic.label] }));
  return (
    <>
      <p className="muted">
        Do you solve this topic more or less often than you usually do, given how hard the problems
        are? 0 is your own average. Focus areas are your 3 lowest topics below 0, strengths your 3
        highest above 0.
      </p>
      <ul className="legend">
        {(["focus", "strength", "other"] as const).map((label) => (
          <li key={label}>
            <span style={{ background: BAR_COLORS[label] }} />
            {label === "other" ? "Other topics" : LABELS[label]}
          </li>
        ))}
      </ul>
      <ResponsiveContainer width="100%" height={bars.length * 26 + 40}>
        <BarChart data={bars} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 0 }}>
          <CartesianGrid horizontal={false} stroke={colors.grid} />
          <XAxis
            type="number"
            // At least -0.2 to 0.2, so that small differences do not look dramatic.
            domain={[
              (min: number) => Math.min(-0.2, min),
              (max: number) => Math.max(0.2, max),
            ]}
            tickFormatter={signed}
            {...AXIS}
          />
          {/* interval 0 shows every name instead of skipping some */}
          <YAxis type="category" dataKey="tag" width={130} interval={0} {...AXIS} />
          <Tooltip
            isAnimationActive={false}
            cursor={{ fill: colors.grid, opacity: 0.5 }}
            content={({ active, payload }) =>
              active && payload?.length ? <TopicTooltip topic={payload[0].payload} /> : null
            }
          />
          <ReferenceLine x={0} stroke={colors.axis} />
          <Bar dataKey="score" barSize={14} radius={[0, 4, 4, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </>
  );
}

function TopicTooltip({ topic }: { topic: Topic }) {
  return (
    <div className="tooltip">
      <strong>{signed(topic.score!)}</strong> {topic.label !== "other" && LABELS[topic.label]}
      <br />
      {topic.tag}: solved {topic.solved} of {topic.attempted}
    </div>
  );
}

function TopicTable({ topics }: { topics: Topic[] }) {
  return (
    // On a phone the table scrolls sideways inside this box instead of widening the page.
    <div className="table-box" tabIndex={0} role="region" aria-label="Topic table">
      <table>
        <thead>
          <tr>
            <th>Topic</th>
            <th>Group</th>
            <th>Score</th>
            <th>Solved</th>
            <th>Attempted</th>
            <th>Solve rate</th>
            <th>Avg. solved rating</th>
            <th>Avg. wrong tries before solving</th>
          </tr>
        </thead>
        <tbody>
          {topics.map((topic) => (
            <tr key={topic.tag}>
              <th scope="row">{topic.tag}</th>
              <td>{LABELS[topic.label]}</td>
              <td>{topic.score === null ? "–" : signed(topic.score)}</td>
              <td>{topic.solved}</td>
              <td>{topic.attempted}</td>
              <td>{percent(topic.solve_rate)}</td>
              <td>{topic.average_solved_rating?.toFixed(0) ?? "–"}</td>
              <td>{topic.average_wrong_attempts?.toFixed(1) ?? "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import type { Activity } from "./api";
import { heatmapColors } from "./chartStyle";

const DAY = 24 * 60 * 60 * 1000;

// The backend already converted all days to the viewer's time zone. Here they are only calendar
// dates, so everything is calculated in UTC, where each day has exactly 24 hours.
const toTime = (day: string) => Date.parse(`${day}T00:00:00Z`);
const toDay = (time: number) => new Date(time).toISOString().slice(0, 10);
const format = (day: string, options: Intl.DateTimeFormatOptions) =>
  new Date(toTime(day)).toLocaleDateString("en", { ...options, timeZone: "UTC" });

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

/** The lowest number of submissions for each color. */
const LEVELS = [0, 1, 3, 6, 10];

function colorFor(submissions: number): string {
  const level = LEVELS.findLastIndex((lowest) => submissions >= lowest);
  return heatmapColors[level];
}

export function ActivityCard({ activity }: { activity: Activity }) {
  const total = activity.days.reduce((sum, day) => sum + day.submissions, 0);
  return (
    <section className="card full">
      <h2>Activity</h2>
      <dl className="streaks">
        <div>
          <dt>Current streak</dt>
          <dd>{plural(activity.current_streak, "day")}</dd>
        </div>
        <div>
          <dt>Longest streak ever</dt>
          <dd>{plural(activity.longest_streak, "day")}</dd>
        </div>
        <div>
          <dt>In the last 12 months</dt>
          <dd>{plural(total, "submission")}</dd>
        </div>
      </dl>
      <Heatmap activity={activity} />
    </section>
  );
}

function Heatmap({ activity }: { activity: Activity }) {
  const [selected, setSelected] = useState<string | null>(null);
  const scrollBox = useRef<HTMLDivElement>(null);

  // On a phone the year does not fit. Start at the right end, where the latest days are.
  useEffect(() => {
    const box = scrollBox.current;
    if (box) box.scrollLeft = box.scrollWidth;
  }, [activity]);

  const counts = new Map(activity.days.map((day) => [day.day, day.submissions]));
  const days: string[] = [];
  for (let time = toTime(activity.first_day); time <= toTime(activity.today); time += DAY) {
    days.push(toDay(time));
  }
  const mondays = days.filter((_, index) => index % 7 === 0); // one per column

  return (
    <>
      <div className="heatmap-box" ref={scrollBox}>
        <div className="months" aria-hidden="true">
          {mondays.map((monday, index) => {
            const month = format(monday, { month: "short" });
            const isNew = index === 0 || month !== format(mondays[index - 1], { month: "short" });
            // A label in the very first column could touch the next one.
            return <span key={monday}>{isNew && index > 0 ? month : ""}</span>;
          })}
        </div>
        <div
          className="heatmap"
          role="img"
          aria-label={`Calendar of the last 12 months: submissions on ${plural(counts.size, "day")}`}
          onPointerLeave={() => setSelected(null)}
        >
          {days.map((day) => (
            <span
              key={day}
              style={{ background: colorFor(counts.get(day) ?? 0) }}
              onPointerEnter={() => setSelected(day)}
              onClick={() => setSelected(day)}
            />
          ))}
        </div>
      </div>
      <div className="heatmap-footer">
        <span>
          {selected
            ? `${format(selected, { weekday: "short", day: "numeric", month: "short", year: "numeric" })}: ${plural(counts.get(selected) ?? 0, "submission")}`
            : "Point at or tap a day to see its number."}
        </span>
        <ul className="legend" aria-label="Submissions per day">
          {LEVELS.map((lowest, index) => (
            <li key={lowest}>
              <span style={{ background: heatmapColors[index] }} />
              {rangeLabel(index)}
            </li>
          ))}
        </ul>
      </div>
    </>
  );
}

/** "0", "1–2", "3–5", "6–9", "10+" */
function rangeLabel(index: number): string {
  if (index === LEVELS.length - 1) return `${LEVELS[index]}+`;
  const highest = LEVELS[index + 1] - 1;
  return highest === LEVELS[index] ? `${highest}` : `${LEVELS[index]}–${highest}`;
}

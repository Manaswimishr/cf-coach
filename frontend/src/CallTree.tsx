import { useEffect, useMemo, useRef } from "react";
import type { Call, Recording } from "./api";
import { callLabel, openCalls, placeCalls } from "./calls";

const LINE = 16; // height of a line of text
const LEVEL_GAP = 28;
const GAP = 12;
const LETTER = 7.5; // width of a letter
const MAX_LETTERS = 16;

const shorten = (text: string) =>
  text.length > MAX_LETTERS ? `${text.slice(0, MAX_LETTERS - 1)}…` : text;

/** "fib(4)" in one line. If a label of this tree is longer: the name, and below it the arguments. */
function labelLines(call: Call, inOneLine: boolean): string[] {
  if (inOneLine) return [callLabel(call)];
  return [shorten(call.function), shorten(`(${call.arguments.join(", ")})`)];
}

/** Every call is a box below its caller. The tree grows during the replay. */
export function CallTree({ recording, index }: { recording: Recording; index: number }) {
  const { calls, steps } = recording;
  const scrollBox = useRef<HTMLDivElement>(null);
  const nodes = useMemo(() => placeCalls(calls), [calls]);
  // The step at which each call starts.
  const starts = useMemo(
    () => calls.map((_, call) => steps.findIndex((step) => step.call === call)),
    [calls, steps],
  );

  const inOneLine = calls.every((call) => callLabel(call).length <= 12);
  const labels = calls.map((call) => labelLines(call, inOneLine));
  const letters = Math.max(...labels.flat().map((line) => line.length));
  const boxHeight = (inOneLine ? 2 : 3) * LINE + 8; // one more line for the result
  const boxWidth = Math.max(56, letters * LETTER + 16);
  const x = (column: number) => column * (boxWidth + GAP) + boxWidth / 2 + 2;
  const y = (level: number) => level * (boxHeight + LEVEL_GAP) + 2;
  const width = x(Math.max(...nodes.map((node) => node.column))) + boxWidth / 2 + 2;
  const height = y(Math.max(...nodes.map((node) => node.level))) + boxHeight + 2;

  const open = openCalls(recording, index);
  const running = open[0];
  const started = nodes.filter(({ call }) => starts[call] !== -1 && starts[call] <= index);

  // Keep the running call visible in a tree that is larger than its card.
  const runningX = x(nodes[running].column);
  const runningY = y(nodes[running].level);
  useEffect(() => {
    const box = scrollBox.current;
    box?.scrollTo(runningX - box.clientWidth / 2, runningY - box.clientHeight / 2);
  }, [runningX, runningY]);

  return (
    <div className="tree-scroll" ref={scrollBox}>
      <svg
        width={width}
        height={height}
        role="img"
        aria-label={`${started.length} calls so far. Running: ${callLabel(calls[running])}`}
      >
        {started.map(({ call, column, level }) => {
          const { caller } = calls[call];
          if (caller === null) return null;
          return (
            <line
              key={call}
              className={open.includes(call) ? "tree-line open" : "tree-line"}
              x1={x(nodes[caller].column)}
              y1={y(level - 1) + boxHeight}
              x2={x(column)}
              y2={y(level)}
            />
          );
        })}
        {started.map(({ call, column, level }) => {
          const { result } = calls[call];
          const isOpen = open.includes(call);
          const state = call === running ? "running" : isOpen ? "open" : "ended";
          // What a call returned is only known after its end.
          const below = call === running ? "running" : isOpen ? "waiting" : result && `= ${result}`;
          return (
            <g key={call} className={`tree-call ${state}`}>
              <title>{callLabel(calls[call]) + (!isOpen && result ? ` = ${result}` : "")}</title>
              <rect
                x={x(column) - boxWidth / 2}
                y={y(level)}
                width={boxWidth}
                height={boxHeight}
                rx={6}
              />
              {labels[call].map((line, i) => (
                <text key={i} x={x(column)} y={y(level) + LINE * (i + 1)}>
                  {line}
                </text>
              ))}
              {below && (
                <text className="tree-result" x={x(column)} y={y(level) + boxHeight - 8}>
                  {shorten(below)}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

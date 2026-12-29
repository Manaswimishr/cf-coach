import type { Box, Pointer, Shape } from "./shapes";

/** Draws an array as a row of boxes, or as a grid, with arrows for its index variables. */
export function ArrayDrawing({ shape }: { shape: Shape }) {
  const { isGrid, rows, length, outside } = shape;
  const shown = isGrid ? rows.length : rows[0].length;
  return (
    <>
      {length === 0 && <p className="muted">empty</p>}
      {length > 0 && (isGrid ? <Grid shape={shape} /> : <Row shape={shape} />)}
      {length > shown && (
        <p className="muted">
          The first {shown} of {length.toLocaleString("en")} {isGrid ? "rows" : "items"}.
        </p>
      )}
      {outside.length > 0 && (
        <p className="muted">
          Not at a box: {outside.map(({ name, position }) => `${name} = ${position}`).join(", ")}
        </p>
      )}
    </>
  );
}

function namesAt(pointers: Pointer[], position: number): string[] {
  return pointers.filter((pointer) => pointer.position === position).map(({ name }) => name);
}

/** The names below each other and an arrow, so that long names do not make the box wider. */
function ArrowDown({ names }: { names: string[] }) {
  if (names.length === 0) return null;
  return (
    <span className="pointer">
      {names.map((name) => (
        <span key={name}>{name}</span>
      ))}
      <span>↓</span>
    </span>
  );
}

const boxClass = (box: Box) => (box.changed ? "box box-changed" : "box");

function Row({ shape }: { shape: Shape }) {
  const { rows, numbered, columnPointers } = shape;
  // Space for all names at one box. Without it, the page jumps when two arrows meet.
  const lines = columnPointers.length === 0 ? 0 : columnPointers.length + 1;
  return (
    <ol className="boxes">
      {rows[0].map((box, position) => (
        <li key={position}>
          <div className="arrow-space" style={{ height: `${lines * 1.125}rem` }}>
            <ArrowDown names={namesAt(columnPointers, position)} />
          </div>
          <span className={boxClass(box)}>{box.text}</span>
          {numbered && <span className="position">{position}</span>}
        </li>
      ))}
    </ol>
  );
}

function Grid({ shape }: { shape: Shape }) {
  const { rows, rowPointers, columnPointers } = shape;
  const width = Math.max(0, ...rows.map((row) => row.length));
  const columns = Array.from({ length: width }, (_, column) => column);
  return (
    <div className="grid-scroll">
      <table className="grid">
        <thead>
          <tr>
            <td />
            {columns.map((column) => (
              <th key={column} scope="col">
                <ArrowDown names={namesAt(columnPointers, column)} />
                <span className="position">{column}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => {
            const names = namesAt(rowPointers, r);
            return (
              <tr key={r}>
                <th scope="row">
                  <span className="pointer">{names.length > 0 && `${names.join(", ")} → `}</span>
                  <span className="position">{r}</span>
                </th>
                {row.map((box, c) => {
                  const pointed = names.length > 0 || namesAt(columnPointers, c).length > 0;
                  return (
                    <td key={c} className={pointed ? `${boxClass(box)} box-pointed` : boxClass(box)}>
                      {box.text}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

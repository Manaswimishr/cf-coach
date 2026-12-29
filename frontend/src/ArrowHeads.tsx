/** The ends of the lines in our SVG drawings: markerEnd={arrowHead(isActive)}. */
export function ArrowHeads() {
  return (
    <defs>
      {["edge-end", "edge-end-changed"].map((id) => (
        <marker
          key={id}
          id={id}
          viewBox="0 0 8 8"
          refX={7.5}
          refY={4}
          markerWidth={8}
          markerHeight={8}
          markerUnits="userSpaceOnUse"
          orient="auto-start-reverse"
        >
          <path d="M 0 0 L 8 4 L 0 8 z" />
        </marker>
      ))}
    </defs>
  );
}

export const arrowHead = (isChanged: boolean) => `url(#${isChanged ? "edge-end-changed" : "edge-end"})`;

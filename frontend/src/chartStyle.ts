/** Colors shared by the charts. Blue and red stay distinguishable for color-blind people. */
export const colors = {
  line: "#257de0",
  strength: "#257de0",
  neutral: "#9aa5b1",
  focus: "#dc3c3d",
  grid: "#e6eaee",
  axis: "#9aa5b1",
  text: "#52606d",
};

/** The same quiet look for every axis. */
export const AXIS = {
  tick: { fill: colors.text, fontSize: 12 },
  tickLine: false,
  axisLine: { stroke: colors.grid },
};

/** From no submissions to many: one color that gets darker. */
export const heatmapColors = ["#e6eaee", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"];

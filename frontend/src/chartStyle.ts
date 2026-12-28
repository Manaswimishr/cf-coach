/** Colors shared by the charts. Blue and red stay distinguishable for color-blind people. */
export const colors = {
  line: "#257de0",
  strong: "#257de0",
  average: "#9aa5b1",
  weak: "#dc3c3d",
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

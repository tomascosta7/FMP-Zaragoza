import type { ReactNode } from "react";

// FIBA court in metres: x along the length (0-28), y across the width (0-15).
// Drawn with y = 15 at the top (far sideline), like the broadcast camera view.
const L = 28;
const W = 15;
const RIM = 1.575;
const R3 = 6.75;
const KEY_W = 4.9;
const KEY_L = 5.8;

function threeArc(side: 0 | 1): string {
  const rimX = side === 0 ? RIM : L - RIM;
  const dy = W / 2 - 0.9; // corner lines 0.9 m from the sidelines
  const dx = Math.sqrt(R3 * R3 - dy * dy);
  const bx = side === 0 ? 0 : L;
  const ax = side === 0 ? rimX + dx : rimX - dx;
  const sweep = side === 0 ? 1 : 0;
  return `M ${bx} ${0.9} L ${ax} ${0.9} A ${R3} ${R3} 0 0 ${sweep} ${ax} ${W - 0.9} L ${bx} ${W - 0.9}`;
}

export function CourtLines() {
  const stroke = { stroke: "#7c6f62", strokeWidth: 0.06, fill: "none" } as const;
  return (
    <g>
      <rect x={0} y={0} width={L} height={W} {...stroke} />
      <line x1={L / 2} y1={0} x2={L / 2} y2={W} {...stroke} />
      <circle cx={L / 2} cy={W / 2} r={1.8} {...stroke} />
      {([0, 1] as const).map((s) => {
        const bx = s === 0 ? 0 : L;
        const kx = s === 0 ? 0 : L - KEY_L;
        const ftx = s === 0 ? KEY_L : L - KEY_L;
        const rimX = s === 0 ? RIM : L - RIM;
        return (
          <g key={s}>
            <rect x={kx} y={W / 2 - KEY_W / 2} width={KEY_L} height={KEY_W} fill="#efd8d8" stroke="#7c6f62" strokeWidth={0.06} />
            <circle cx={ftx} cy={W / 2} r={1.8} {...stroke} />
            <path d={threeArc(s)} {...stroke} />
            <circle cx={rimX} cy={W / 2} r={0.23} stroke="#c8102e" strokeWidth={0.06} fill="none" />
            <line x1={bx} y1={W / 2 - 0.9} x2={bx} y2={W / 2 + 0.9} stroke="#7c6f62" strokeWidth={0.15} />
          </g>
        );
      })}
    </g>
  );
}

/** Court with children drawn in court metres (y flipped so the far sideline is on top). */
export function Court({ children, height = 300 }: { children?: ReactNode; height?: number }) {
  const pad = 0.8;
  return (
    <svg
      viewBox={`${-pad} ${-pad} ${L + 2 * pad} ${W + 2 * pad}`}
      style={{ width: "100%", height, display: "block" }}
      preserveAspectRatio="xMidYMid meet"
    >
      <rect x={-pad} y={-pad} width={L + 2 * pad} height={W + 2 * pad} fill="#f6efe4" rx={0.4} />
      <g transform={`translate(0 ${W}) scale(1 -1)`}>
        <CourtLines />
        {children}
      </g>
    </svg>
  );
}

/** Text inside the flipped court group must be flipped back to read normally. */
export function CourtText({ x, y, children, size = 0.55, color = "#222" }: {
  x: number; y: number; children: ReactNode; size?: number; color?: string;
}) {
  return (
    <text x={x} y={-y} transform="scale(1 -1)" fontSize={size} fill={color} textAnchor="middle"
      dominantBaseline="central" fontWeight={700} style={{ pointerEvents: "none" }}>
      {children}
    </text>
  );
}

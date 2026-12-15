// FIBA court lines as polylines in metres (x 0-28 along the length, y 0-15 across), for
// projecting onto broadcast frames with a court->image homography.
const L = 28, W = 15, RIM = 1.575, R3 = 6.75, KEY_W = 4.9, KEY_L = 5.8;

function arc(cx: number, cy: number, r: number, a0: number, a1: number, n = 48): [number, number][] {
  return Array.from({ length: n + 1 }, (_, i) => {
    const a = a0 + ((a1 - a0) * i) / n;
    return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
  });
}

export function courtPolylines(): [number, number][][] {
  const lines: [number, number][][] = [
    [[0, 0], [L, 0], [L, W], [0, W], [0, 0]],
    [[L / 2, 0], [L / 2, W]],
    arc(L / 2, W / 2, 1.8, 0, 2 * Math.PI),
  ];
  for (const side of [0, 1]) {
    const sgn = side === 0 ? 1 : -1;
    const bx = side === 0 ? 0 : L;
    const ft = bx + sgn * KEY_L;
    const rim = bx + sgn * RIM;
    lines.push([[bx, W / 2 - KEY_W / 2], [ft, W / 2 - KEY_W / 2], [ft, W / 2 + KEY_W / 2], [bx, W / 2 + KEY_W / 2]]);
    lines.push(arc(ft, W / 2, 1.8, 0, 2 * Math.PI));
    const half = Math.asin((W / 2 - 0.9) / R3);
    const a = side === 0 ? arc(rim, W / 2, R3, -half, half) : arc(rim, W / 2, R3, Math.PI - half, Math.PI + half);
    lines.push([[bx, a[0][1]], ...a, [bx, a[a.length - 1][1]]]);
  }
  return lines;
}

export function project(H: number[][], x: number, y: number): [number, number] | null {
  const u = H[0][0] * x + H[0][1] * y + H[0][2];
  const v = H[1][0] * x + H[1][1] * y + H[1][2];
  const w = H[2][0] * x + H[2][1] * y + H[2][2];
  if (w <= 1e-6) return null;            // behind the camera
  return [u / w, v / w];
}

/** SVG path of all court lines projected into the image. */
export function projectedPath(H: number[][]): string {
  return courtPolylines().map((pl) => {
    let d = "";
    let pen = false;
    for (let i = 0; i < pl.length - 1; i++) {
      for (let k = 0; k <= 8; k++) {                 // densify so straight court lines stay right under perspective
        const t = k / 8;
        const x = pl[i][0] + (pl[i + 1][0] - pl[i][0]) * t;
        const y = pl[i][1] + (pl[i + 1][1] - pl[i][1]) * t;
        const p = project(H, x, y);
        if (!p || Math.abs(p[0]) > 6000 || Math.abs(p[1]) > 6000) { pen = false; continue; }
        d += `${pen ? "L" : "M"}${p[0].toFixed(1)} ${p[1].toFixed(1)} `;
        pen = true;
      }
    }
    return d;
  }).join(" ");
}

/** R10 — canvas caliper geometry, free of React and Tauri. */

export interface CaliperPoint {
  x: number;
  y: number;
}

export interface CaliperMeasurement {
  p1: CaliperPoint;
  p2: CaliperPoint;
  /** Horizontal delta in font units. */
  dx: number;
  /** Vertical delta in font units. */
  dy: number;
  /** Euclidean distance in font units. */
  distance: number;
  /** Signed angle in degrees, -180..180, measured like `Math.atan2(dy, dx)`. */
  angleDeg: number;
  midpoint: CaliperPoint;
}

/** Exact measurement between two font-unit points; formatting stays in the UI. */
export function measureCaliper(p1: CaliperPoint, p2: CaliperPoint): CaliperMeasurement {
  const dx = p2.x - p1.x;
  const dy = p2.y - p1.y;
  const distance = Math.hypot(dx, dy);
  const angleDeg = distance === 0 ? 0 : (Math.atan2(dy, dx) * 180) / Math.PI;
  return {
    p1: { x: p1.x, y: p1.y },
    p2: { x: p2.x, y: p2.y },
    dx,
    dy,
    distance,
    angleDeg,
    midpoint: { x: (p1.x + p2.x) / 2, y: (p1.y + p2.y) / 2 },
  };
}

/** Angles read cleanly without pretending to more precision than the canvas has. */
export function formatAngle(value: number): string {
  if (!Number.isFinite(value)) return "—";
  const rounded = Math.round(value * 10) / 10;
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1);
}

/** Compact badge used on the canvas and in the status strip. */
export function caliperLabel(
  measurement: CaliperMeasurement,
  format: (value: number) => string = (value) => String(Math.round(value * 10) / 10),
): string {
  return [
    `D ${format(measurement.distance)}`,
    `ΔX ${format(measurement.dx)}`,
    `ΔY ${format(measurement.dy)}`,
    `∠ ${formatAngle(measurement.angleDeg)}°`,
  ].join(" · ");
}

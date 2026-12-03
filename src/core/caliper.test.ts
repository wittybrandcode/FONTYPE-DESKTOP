import { describe, expect, it } from "vitest";
import { caliperLabel, formatAngle, measureCaliper } from "./caliper";

describe("caliper", () => {
  it("measures distance, deltas, angle and midpoint in font units", () => {
    const measurement = measureCaliper({ x: 100, y: 200 }, { x: 400, y: 600 });
    expect(measurement.dx).toBe(300);
    expect(measurement.dy).toBe(400);
    expect(measurement.distance).toBe(500);
    expect(measurement.angleDeg).toBeCloseTo(53.13, 2);
    expect(measurement.midpoint).toEqual({ x: 250, y: 400 });
    expect(measurement.p1).toEqual({ x: 100, y: 200 });
    expect(measurement.p2).toEqual({ x: 400, y: 600 });
  });

  it("keeps negative deltas and avoids NaN on a zero-length measurement", () => {
    const left = measureCaliper({ x: 50, y: 80 }, { x: -50, y: 30 });
    expect(left.dx).toBe(-100);
    expect(left.dy).toBe(-50);

    const zero = measureCaliper({ x: 12, y: 7 }, { x: 12, y: 7 });
    expect(zero.distance).toBe(0);
    expect(zero.angleDeg).toBe(0);
    expect(formatAngle(zero.angleDeg)).toBe("0");
  });

  it("formats a compact badge with the caller's precision", () => {
    const measurement = measureCaliper({ x: 0, y: 0 }, { x: 125.4, y: -30.2 });
    const label = caliperLabel(measurement, (value) => value.toFixed(1));
    expect(label).toContain("D 129.0");
    expect(label).toContain("ΔX 125.4");
    expect(label).toContain("ΔY -30.2");
    expect(label).toContain("∠ -13.5°");
  });
});

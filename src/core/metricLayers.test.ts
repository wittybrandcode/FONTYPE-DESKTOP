import { describe, expect, it } from "vitest";
import { metricLayers, metricReadout, metricZones, sideBearingLayers, zoneReadout } from "./metricLayers";
import type { GlyphSlot, GlobalMetrics } from "./types";

const metrics: GlobalMetrics = {
  baseline: 0,
  ascender: 800,
  descender: -200,
  capHeight: null,
  arabicBodyHeight: 500,
  markTopZone: 850,
  markBottomZone: -250,
  metricLocks: { baseline: true },
  metricVisibility: { markBottomZone: false },
};

describe("M4 metric layers", () => {
  it("includes only visible numeric metrics and preserves locks", () => {
    const layers = metricLayers(metrics);
    expect(layers.map((layer) => layer.key)).not.toContain("capHeight");
    expect(layers.map((layer) => layer.key)).not.toContain("markBottomZone");
    expect(layers.find((layer) => layer.key === "baseline")?.locked).toBe(true);
  });

  it("derives side bearings from slot metrics without new fields", () => {
    const slot = {
      metrics: { advanceWidth: 600, leftSideBearing: 40, rightSideBearing: 60 },
    } as GlyphSlot;
    expect(sideBearingLayers(slot).map((layer) => layer.value)).toEqual([0, 40, 540, 600]);
    expect(sideBearingLayers(null)).toEqual([]);
  });

  it("formats compact readouts with dashes for missing metrics", () => {
    expect(metricReadout(metrics, ["baseline", "capHeight"])).toBe("baseline: 0 · capHeight: —");
  });

  it("derives vertical metric zones from metric relationships", () => {
    const zones = metricZones(metrics, null);
    expect(zones.map((zone) => zone.key)).toEqual([
      "zone-ascender",
      "zone-arabic-body",
      "zone-upper-marks",
      "zone-descender",
    ]);
    expect(zones.find((zone) => zone.key === "zone-upper-marks")).toMatchObject({
      from: 500, to: 850, tone: "marks",
    });
    expect(zoneReadout(zones[0])).toBe("0…800");
  });

  it("skips hidden, locked-boundary and invalid zones without new fields", () => {
    const zones = metricZones(
      { ...metrics, metricVisibility: { ...metrics.metricVisibility, ascender: false }, capHeight: 400 },
      null,
    );
    expect(zones.map((zone) => zone.key)).not.toContain("zone-ascender");
    expect(zones.map((zone) => zone.key)).not.toContain("zone-lower-marks");
    expect(zones.find((zone) => zone.key === "zone-descender")?.locked).toBe(true);
  });

  it("derives advance and side-bearing zones from the selected slot", () => {
    const slot = {
      metrics: { advanceWidth: 600, leftSideBearing: 40, rightSideBearing: 60 },
    } as GlyphSlot;
    const zones = metricZones(metrics, slot);
    expect(zones.filter((zone) => zone.axis === "x").map((zone) => [zone.from, zone.to])).toEqual([
      [0, 600], [0, 40], [540, 600],
    ]);
  });

  it("formats fractional zone bounds with one decimal and no trailing zeros", () => {
    const zones = metricZones({ ...metrics, ascender: 812.5 }, null);
    expect(zoneReadout(zones[0])).toBe("0…812.5");
  });
});

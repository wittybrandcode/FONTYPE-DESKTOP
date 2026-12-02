/** M4 — metric and side-bearing layers derived from existing project fields only. */

import type { GlobalMetrics, GlyphSlot } from "./types";

export interface MetricLayer {
  key: string;
  label: string;
  value: number;
  axis: "x" | "y";
  locked: boolean;
  source: "global" | "slot";
}

const GLOBAL_ROWS: Array<[keyof GlobalMetrics, string]> = [
  ["baseline", "خط الأساس"],
  ["ascender", "الصاعد"],
  ["descender", "الهابط"],
  ["capHeight", "ارتفاع الحرف الكبير"],
  ["arabicBodyHeight", "ارتفاع جسم العربي"],
  ["markTopZone", "منطقة العلامات العليا"],
  ["markBottomZone", "منطقة العلامات السفلى"],
];

/** Only visible, non-null global metric lines become canvas layers. */
export function metricLayers(metrics: GlobalMetrics): MetricLayer[] {
  return GLOBAL_ROWS.flatMap(([key, label]) => {
    const value = metrics[key];
    if (typeof value !== "number") return [];
    if (metrics.metricVisibility[key] === false) return [];
    return [{
      key: String(key),
      label,
      value,
      axis: "y" as const,
      locked: metrics.metricLocks[String(key)] === true,
      source: "global" as const,
    }];
  });
}

/** Advance and side-bearing boundaries belong to the selected slot, not to global metrics. */
export function sideBearingLayers(slot: GlyphSlot | null): MetricLayer[] {
  if (!slot) return [];
  const { advanceWidth, leftSideBearing, rightSideBearing } = slot.metrics;
  return [
    { key: "advance:start", label: "أصل التقدّم", value: 0, axis: "x", locked: false, source: "slot" },
    { key: "lsb", label: "الحافة اليسرى", value: leftSideBearing, axis: "x", locked: false, source: "slot" },
    { key: "rsb", label: "الحافة اليمنى", value: advanceWidth - rightSideBearing, axis: "x", locked: false, source: "slot" },
    { key: "advance:end", label: "نهاية التقدّم", value: advanceWidth, axis: "x", locked: false, source: "slot" },
  ];
}

/** Short readout for the canvas legend; null metrics are shown as a dash. */
export function metricReadout(metrics: GlobalMetrics, keys: string[]): string {
  return keys
    .map((key) => {
      const value = metrics[key as keyof GlobalMetrics];
      return `${key}: ${typeof value === "number" ? value : "—"}`;
    })
    .join(" · ");
}

/**
 * A professional type workspace shows metric *areas*, not only their boundary
 * lines. Zones are derived from existing metric relationships so no schema
 * field, required value, or source-font write is introduced.
 */
export interface MetricZone {
  key: string;
  label: string;
  axis: "x" | "y";
  from: number;
  to: number;
  tone: "ascender" | "body" | "cap" | "marks" | "descender" | "advance" | "bearing";
  locked: boolean;
}

const isFiniteNumber = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value);

function zoneVisible(metrics: GlobalMetrics, key: string, sources: string[]): boolean {
  return metrics.metricVisibility[key] !== false
    && sources.every((source) => metrics.metricVisibility[source] !== false);
}

function zoneLocked(metrics: GlobalMetrics, key: string, sources: string[]): boolean {
  return metrics.metricLocks[key] === true
    || sources.some((source) => metrics.metricLocks[source] === true);
}

/** Ordered zones: upper metrics first, baseline, lower metrics, then slot width. */
export function metricZones(metrics: GlobalMetrics, slot: GlyphSlot | null): MetricZone[] {
  const zones: MetricZone[] = [];
  const baseline = isFiniteNumber(metrics.baseline) ? metrics.baseline : 0;

  const addY = (
    key: string,
    label: string,
    from: number,
    to: number,
    tone: MetricZone["tone"],
    sources: string[],
  ): void => {
    if (!isFiniteNumber(from) || !isFiniteNumber(to) || to <= from) return;
    if (!zoneVisible(metrics, key, sources)) return;
    zones.push({
      key, label, axis: "y", from, to, tone,
      locked: zoneLocked(metrics, key, sources),
    });
  };

  const addX = (
    key: string,
    label: string,
    from: number,
    to: number,
    tone: MetricZone["tone"],
  ): void => {
    if (!isFiniteNumber(from) || !isFiniteNumber(to) || to <= from) return;
    if (metrics.metricVisibility[key] === false) return;
    zones.push({
      key, label, axis: "x", from, to, tone,
      locked: metrics.metricLocks[key] === true,
    });
  };

  addY("zone-ascender", "فوق السطر", baseline, metrics.ascender, "ascender", ["baseline", "ascender"]);

  const bodyTop = isFiniteNumber(metrics.arabicBodyHeight) ? metrics.arabicBodyHeight : null;
  const capTop = isFiniteNumber(metrics.capHeight) ? metrics.capHeight : null;
  if (bodyTop !== null) {
    addY("zone-arabic-body", "جسم الحرف العربي", baseline, bodyTop, "body", ["baseline", "arabicBodyHeight"]);
  }
  if (capTop !== null) {
    addY("zone-cap-height", "ارتفاع الحرف الكبير", baseline, capTop, "cap", ["baseline", "capHeight"]);
  }

  const upperMarkBase = Math.max(baseline, bodyTop ?? baseline, capTop ?? baseline);
  const upperSources = bodyTop !== null
    ? ["markTopZone", "arabicBodyHeight"]
    : capTop !== null ? ["markTopZone", "capHeight"] : ["markTopZone", "baseline"];
  addY("zone-upper-marks", "منطقة العلامات العليا", upperMarkBase, metrics.markTopZone, "marks", upperSources);

  addY("zone-descender", "تحت السطر", metrics.descender, baseline, "descender", ["baseline", "descender"]);
  const lowerMarkTop = Math.min(isFiniteNumber(metrics.descender) ? metrics.descender : baseline, baseline);
  addY("zone-lower-marks", "منطقة العلامات السفلى", metrics.markBottomZone, lowerMarkTop, "marks", ["markBottomZone", "descender"]);

  if (slot) {
    const { advanceWidth, leftSideBearing, rightSideBearing } = slot.metrics;
    addX("zone-advance", "عرض التقدّم", 0, advanceWidth, "advance");
    addX("zone-lsb", "الحافة اليسرى", 0, leftSideBearing, "bearing");
    addX("zone-rsb", "الحافة اليمنى", advanceWidth - rightSideBearing, advanceWidth, "bearing");
  }

  return zones;
}

/** Compact range label for the canvas legend and accessibility readouts. */
export function zoneReadout(zone: MetricZone): string {
  return `${formatZoneValue(zone.from)}…${formatZoneValue(zone.to)}`;
}

/** Keeps integer font units clean and fractional metrics readable. */
export function formatZoneValue(value: number): string {
  const rounded = Math.round(value * 10) / 10;
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1);
}

/**
 * Helpers for the local-font working-copy flow.
 *
 * The engine result is treated as untrusted data: only the fields needed by
 * the Rust command are kept, and the source fingerprint is preserved verbatim.
 */
import type {
  CreateProjectFromFontArgs,
  ImportedFontData,
  ImportedFontGlyph,
  ValidationFinding,
} from "./types";

function text(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function number(value: unknown, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function boundsOf(value: unknown): [number, number, number, number] {
  if (!Array.isArray(value) || value.length !== 4) return [0, 0, 0, 0];
  return [0, 1, 2, 3].map((index) => number(value[index])) as [
    number,
    number,
    number,
    number,
  ];
}

function findingsOf(value: unknown, slotId: string): ValidationFinding[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item): ValidationFinding[] => {
    if (!item || typeof item !== "object") return [];
    const finding = item as Record<string, unknown>;
    const severity = finding.severity;
    return [
      {
        severity:
          severity === "info" || severity === "warning" || severity === "error"
            ? severity
            : "info",
        code: text(finding.code, "FONT_IMPORT"),
        slotId: text(finding.slotId, slotId),
        message: text(finding.message),
        hint: text(finding.hint),
      },
    ];
  });
}

function glyphOf(value: unknown): ImportedFontGlyph | null {
  if (!value || typeof value !== "object") return null;
  const item = value as Record<string, unknown>;
  const slotId = text(item.slotId).trim();
  const glyphName = text(item.glyphName).trim();
  if (!slotId || !glyphName) return null;
  const anchors = Array.isArray(item.anchors)
    ? item.anchors.flatMap((anchor): ImportedFontGlyph["anchors"] => {
        if (!anchor || typeof anchor !== "object") return [];
        const value = anchor as Record<string, unknown>;
        const name = text(value.name).trim();
        if (!name) return [];
        return [
          {
            name,
            class: text(value.class, name),
            x: number(value.x),
            y: number(value.y),
          },
        ];
      })
    : [];
  return {
    slotId,
    characterName: text(item.characterName, glyphName),
    unicode: text(item.unicode),
    glyphName,
    form: text(item.form, "base"),
    joiningType: text(item.joiningType, "U"),
    group: text(item.group, "other"),
    markClass: typeof item.markClass === "string" ? item.markClass : null,
    advanceWidth: Math.max(0, number(item.advanceWidth, 600)),
    leftSideBearing: number(item.leftSideBearing),
    rightSideBearing: number(item.rightSideBearing),
    previewPath: text(item.previewPath),
    bounds: boundsOf(item.bounds),
    contours: Math.max(0, Math.floor(number(item.contours))),
    segments: Math.max(0, Math.floor(number(item.segments))),
    anchors,
    findings: findingsOf(item.findings, slotId),
  };
}

/** Validates and trims the Python engine result into a stable contract. */
export function normalizeImportedFont(value: unknown): ImportedFontData | null {
  if (!value || typeof value !== "object") return null;
  const item = value as Record<string, unknown>;
  if (item.ok !== true) return null;
  const sourcePath = text(item.sourcePath).trim();
  const fingerprint = text(item.fingerprint).trim();
  const glyphs = Array.isArray(item.glyphs)
    ? item.glyphs
        .map(glyphOf)
        .filter((glyph): glyph is ImportedFontGlyph => glyph !== null)
    : [];
  if (!sourcePath || !fingerprint.startsWith("sha256:") || glyphs.length === 0) {
    return null;
  }
  const upm = number(item.upm, 1000) === 2048 ? 2048 : 1000;
  const metrics =
    item.metrics && typeof item.metrics === "object"
      ? (item.metrics as Record<string, unknown>)
      : {};
  return {
    ok: true,
    sourcePath,
    sourceFileName: text(item.sourceFileName) || sourcePath.split(/[\\/]/).pop() || "",
    fingerprint,
    familyName: text(item.familyName, "خط مستورد"),
    styleName: text(item.styleName, "Regular"),
    upm,
    metrics: {
      ascender: number(metrics.ascender, upm * 0.8),
      descender: number(metrics.descender, -upm * 0.25),
    },
    glyphs,
    warnings: Array.isArray(item.warnings)
      ? item.warnings.filter((value): value is string => typeof value === "string")
      : [],
  };
}

/** A readable default that makes it obvious the result is a working copy. */
export function defaultWorkingCopyName(data: ImportedFontData): string {
  const family = data.familyName.trim() || data.sourceFileName.replace(/\.(ttf|otf)$/i, "");
  return `${family || "خط"} نسخة عمل`;
}

export function createArgsFromImportedFont(
  data: ImportedFontData,
  parent: string,
  name: string,
): CreateProjectFromFontArgs {
  return {
    parent,
    name: name.trim(),
    sourcePath: data.sourcePath,
    fingerprint: data.fingerprint,
    familyName: data.familyName,
    styleName: data.styleName,
    upm: data.upm,
    metrics: { ...data.metrics },
    glyphs: data.glyphs.map((glyph) => ({
      ...glyph,
      findings: glyph.findings.map((finding) => ({ ...finding })),
      anchors: glyph.anchors.map((anchor) => ({ ...anchor })),
    })),
    warnings: [...data.warnings],
  };
}

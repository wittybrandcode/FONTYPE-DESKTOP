import { describe, expect, it } from "vitest";
import {
  createArgsFromImportedFont,
  defaultWorkingCopyName,
  normalizeImportedFont,
} from "./fontImport";

const engineResult = {
  ok: true,
  sourcePath: "D:/fonts/arabic.ttf",
  sourceFileName: "arabic.ttf",
  fingerprint: "sha256:abc123",
  familyName: "خط عربي",
  styleName: "Regular",
  upm: 1000,
  metrics: { ascender: 800, descender: -200 },
  warnings: ["راجع المراسي"],
  glyphs: [
    {
      slotId: "font-beh",
      characterName: "U+0628",
      unicode: "U+0628",
      glyphName: "beh",
      form: "base",
      joiningType: "U",
      group: "letters",
      markClass: null,
      advanceWidth: 600,
      leftSideBearing: 0,
      rightSideBearing: 100,
      previewPath: "M10 0 H500 V600 H10 Z",
      bounds: [10, 0, 500, 600],
      contours: 1,
      segments: 4,
      anchors: [],
      findings: [],
    },
    {
      slotId: "font-fatha",
      characterName: "U+064E",
      unicode: "U+064E",
      glyphName: "fatha",
      form: "mark",
      joiningType: "U",
      group: "marks",
      markClass: "marks",
      advanceWidth: 0,
      leftSideBearing: 0,
      rightSideBearing: 0,
      previewPath: "M0 0 L100 100 L200 0 Z",
      bounds: [0, 0, 200, 100],
      contours: 1,
      segments: 2,
      anchors: [],
      findings: [
        {
          severity: "warning",
          code: "FONT_EMPTY_OUTLINE",
          slotId: "font-fatha",
          message: "رسم ناقص",
          hint: "راجع الرسم",
        },
      ],
    },
  ],
};

describe("local font working copy", () => {
  it("normalizes every glyph and preserves the source fingerprint", () => {
    const data = normalizeImportedFont(engineResult);
    expect(data).not.toBeNull();
    expect(data?.glyphs).toHaveLength(2);
    expect(data?.fingerprint).toBe("sha256:abc123");
    expect(data?.glyphs[1].findings[0].code).toBe("FONT_EMPTY_OUTLINE");

    const args = createArgsFromImportedFont(data!, "D:/projects", "نسخة عمل");
    expect(args.sourcePath).toBe("D:/fonts/arabic.ttf");
    expect(args.fingerprint).toBe("sha256:abc123");
    expect(args.glyphs).toHaveLength(2);
    expect(args.warnings).toEqual(["راجع المراسي"]);
    expect(args.parent).toBe("D:/projects");
  });

  it("never treats a changed engine payload as importable", () => {
    expect(normalizeImportedFont({ ...engineResult, ok: false })).toBeNull();
    expect(normalizeImportedFont({ ...engineResult, fingerprint: "" })).toBeNull();
    expect(normalizeImportedFont({ ...engineResult, glyphs: [] })).toBeNull();
  });

  it("names the editable copy clearly", () => {
    const data = normalizeImportedFont(engineResult)!;
    expect(defaultWorkingCopyName(data)).toBe("خط عربي نسخة عمل");
  });
});

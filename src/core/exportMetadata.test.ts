import { describe, expect, it } from "vitest";
import { exportNamePatch } from "./exportMetadata";

describe("exportNamePatch", () => {
  it("keeps Arabic family and style names for the exported font", () => {
    expect(exportNamePatch("  خطي الجديد  ", " عريض ")).toEqual({
      familyName: "خطي الجديد",
      styleName: "عريض",
    });
  });

  it("falls back when the export name is cleared", () => {
    expect(exportNamePatch("   ", "")).toEqual({
      familyName: "FONTYPE",
      styleName: "Regular",
    });
  });
});

/** Normalizes the designer-facing names used for font export. */
export interface ExportNamePatch {
  familyName: string;
  styleName: string;
}

export function exportNamePatch(family: string, style: string): ExportNamePatch {
  return {
    familyName: family.trim() || "FONTYPE",
    styleName: style.trim() || "Regular",
  };
}

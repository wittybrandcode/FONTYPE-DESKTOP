"""Read-only importer for local OpenType/TrueType fonts.

The source font is opened from an in-memory copy: this module never writes to
it. Every glyph in the font is returned as an editable project glyph record in
font units, together with the SHA-256 fingerprint of the source file.
"""

from __future__ import annotations

import hashlib
from io import BytesIO
from pathlib import Path
from typing import Any

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

from .protocol import EngineError

MAX_FONT_BYTES = 64 * 1024 * 1024
MAX_GLYPHS = 20_000
SUPPORTED_SUFFIXES = {".ttf", ".otf"}
SUPPORTED_UPM = (1000, 2048)


def _number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if result == result and abs(result) != float("inf") else default


def _group_for(cp: int | None) -> str:
    if cp is None:
        return "other"
    if 0x0300 <= cp <= 0x036F or 0x064B <= cp <= 0x065F or 0x0670 == cp:
        return "marks"
    if 0x0600 <= cp <= 0x06FF or 0x0750 <= cp <= 0x077F or 0x08A0 <= cp <= 0x08FF:
        return "letters"
    if 0x0030 <= cp <= 0x0039 or 0x0660 <= cp <= 0x0669 or 0x06F0 <= cp <= 0x06F9:
        return "digits"
    if 0x2000 <= cp <= 0x206F or 0x0609 <= cp <= 0x060A or 0x066A <= cp <= 0x066D:
        return "punctuation"
    if 0x2190 <= cp <= 0x2BFF or 0x1F300 <= cp <= 0x1FAFF:
        return "symbols"
    if 0x0041 <= cp <= 0x007A or 0x00C0 <= cp <= 0x02FF:
        return "letters"
    return "other"


def _form_for(cp: int | None, group: str) -> str:
    return "mark" if group == "marks" else "base"


def _count_path(path: str) -> tuple[int, int]:
    contours = path.count("M")
    segments = sum(path.count(token) for token in ("L", "C", "Q"))
    return contours, segments


def import_font(params: dict[str, Any]) -> dict[str, Any]:
    """Return all glyphs of a local font plus the source fingerprint."""

    raw_path = str(params.get("fontPath") or "").strip()
    if not raw_path:
        raise EngineError("FONT_PATH_REQUIRED", "لم يتم اختيار ملف خط محلي.")
    source = Path(raw_path)
    if source.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise EngineError(
            "FONT_FORMAT_UNSUPPORTED",
            "الصيغة المدعومة هي TTF أو OTF فقط.",
            {"sourceFileName": source.name},
        )
    if not source.is_file():
        raise EngineError("FONT_NOT_FOUND", "ملف الخط المحدد غير موجود.")
    try:
        data = source.read_bytes()
    except OSError as exc:
        raise EngineError("FONT_UNREADABLE", f"تعذّرت قراءة ملف الخط: {exc}") from exc
    if not data:
        raise EngineError("FONT_EMPTY", "ملف الخط فارغ.")
    if len(data) > MAX_FONT_BYTES:
        raise EngineError("FONT_TOO_LARGE", "حجم ملف الخط يتجاوز الحد المسموح محلياً.")

    fingerprint = "sha256:" + hashlib.sha256(data).hexdigest()
    try:
        font = TTFont(BytesIO(data), lazy=True)
    except Exception as exc:
        raise EngineError("FONT_INVALID", f"ملف الخط غير صالح: {exc}") from exc

    try:
        try:
            source_upm = int(font["head"].unitsPerEm)
        except Exception as exc:
            raise EngineError(
                "FONT_INVALID", "لم يتم العثور على وحدة قياس صالحة في الخط."
            ) from exc
        if source_upm < 100 or source_upm > 16384:
            raise EngineError("FONT_INVALID", "وحدة قياس الخط غير صالحة.")

        target_upm = source_upm if source_upm in SUPPORTED_UPM else 1000
        scale = target_upm / source_upm

        name_table = font["name"]
        family = str(name_table.getDebugName(1) or source.stem).strip() or source.stem
        style = str(name_table.getDebugName(2) or "Regular").strip() or "Regular"

        try:
            ascender = _number(font["hhea"].ascent) * scale
            descender = _number(font["hhea"].descender) * scale
        except Exception:
            try:
                ascender = _number(font["OS/2"].sTypoAscender) * scale
                descender = _number(font["OS/2"].sTypoDescender) * scale
            except Exception:
                ascender = target_upm * 0.8
                descender = -target_upm * 0.25

        try:
            cmap = font.getBestCmap() or {}
        except Exception:
            cmap = {}
        codepoints: dict[str, list[int]] = {}
        for codepoint, glyph_name in cmap.items():
            codepoints.setdefault(str(glyph_name), []).append(int(codepoint))
        for values in codepoints.values():
            values.sort()

        glyph_order = list(font.getGlyphOrder())
        if not glyph_order:
            raise EngineError("FONT_INVALID", "الخط لا يحتوي على محارف.")
        if len(glyph_order) > MAX_GLYPHS:
            raise EngineError("FONT_TOO_LARGE", "عدد محارف الخط يتجاوز الحد المسموح.")

        glyph_set = font.getGlyphSet()
        glyphs: list[dict[str, Any]] = []
        warnings: list[str] = []
        matrix = (scale, 0.0, 0.0, scale, 0.0, 0.0)

        for glyph_name in glyph_order:
            try:
                recording = RecordingPen()
                glyph_set[glyph_name].draw(recording)
                transformed = RecordingPen()
                recording.replay(TransformPen(transformed, matrix))

                svg_pen = SVGPathPen(glyph_set)
                transformed.replay(svg_pen)
                preview_path = svg_pen.getCommands()

                bounds_pen = BoundsPen(glyph_set)
                transformed.replay(bounds_pen)
                bounds = bounds_pen.bounds or (0.0, 0.0, 0.0, 0.0)
            except Exception as exc:
                warnings.append(f"تعذّر قراءة رسم الحرف {glyph_name}: {exc}")
                preview_path = ""
                bounds = (0.0, 0.0, 0.0, 0.0)

            try:
                advance, left_bearing = font["hmtx"][glyph_name]
            except Exception:
                advance, left_bearing = target_upm * 0.5, 0.0
            advance = max(0.0, _number(advance, source_upm * 0.5) * scale)
            left_bearing = _number(left_bearing) * scale
            right_bearing = advance - (bounds[2] - bounds[0]) - left_bearing

            points = codepoints.get(glyph_name, [])
            first_cp = points[0] if points else None
            group = _group_for(first_cp)
            slot_id = f"font-{glyph_name}"
            contours, segments = _count_path(preview_path)
            character_name = f"U+{first_cp:04X}" if first_cp is not None else glyph_name
            unicode_value = f"U+{first_cp:04X}" if first_cp is not None else ""
            findings: list[dict[str, str]] = []
            if len(points) > 1:
                extras = ", ".join(f"U+{cp:04X}" for cp in points[1:])
                findings.append(
                    {
                        "severity": "info",
                        "code": "FONT_ALT_UNICODES",
                        "slotId": slot_id,
                        "message": f"رموز إضافية تشير إلى هذا الحرف: {extras}",
                        "hint": "يمكن إضافة رموز بديلة لاحقاً من خصائص الخانة.",
                    }
                )
            if not preview_path:
                findings.append(
                    {
                        "severity": "warning",
                        "code": "FONT_EMPTY_OUTLINE",
                        "slotId": slot_id,
                        "message": "لا يوجد رسم لهذا الحرف في الخط المصدر.",
                        "hint": "أضف الرسم يدوياً إذا كان الحرف مطلوباً في المشروع.",
                    }
                )

            glyphs.append(
                {
                    "slotId": slot_id,
                    "characterName": character_name,
                    "unicode": unicode_value,
                    "glyphName": glyph_name,
                    "form": _form_for(first_cp, group),
                    "joiningType": "U",
                    "group": group,
                    "markClass": group if group == "marks" else None,
                    "advanceWidth": advance,
                    "leftSideBearing": left_bearing,
                    "rightSideBearing": right_bearing,
                    "previewPath": preview_path,
                    "bounds": [float(value) for value in bounds],
                    "contours": contours,
                    "segments": segments,
                    "anchors": [],
                    "findings": findings,
                }
            )

        if scale != 1.0:
            warnings.append(
                f"تم تحويل الوحدة من {source_upm} إلى {target_upm} ليناسب المشروع."
            )
        warnings.append(
            "لم تُنقل مراسي الخط الأصلي؛ راجع المراسي في مساحة العمل قبل البناء."
        )

        return {
            "ok": True,
            "sourcePath": str(source),
            "sourceFileName": source.name,
            "fingerprint": fingerprint,
            "familyName": family,
            "styleName": style,
            "upm": target_upm,
            "metrics": {"ascender": ascender, "descender": descender},
            "glyphs": glyphs,
            "warnings": warnings,
        }
    finally:
        try:
            font.close()
        except Exception:
            pass

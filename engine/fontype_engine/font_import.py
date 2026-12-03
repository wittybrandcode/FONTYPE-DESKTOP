"""Read-only importer for local OpenType/TrueType fonts.

The source font is opened from an in-memory copy: this module never writes to
it. Every glyph in the font is returned as an editable project glyph record in
font units, together with the SHA-256 fingerprint of the source file.
"""

from __future__ import annotations

import hashlib
import unicodedata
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


def _drawable_codepoint(cp: int) -> bool:
    """Only real characters become editable slots; controls and spaces do not."""

    try:
        category = unicodedata.category(chr(cp))
    except (ValueError, OverflowError):
        return False
    return not category.startswith("C") and not category.startswith("Z")


def _arabic_first(cp: int) -> tuple[int, int]:
    """Open a font on its Arabic letters, not on .notdef or Latin fallback glyphs."""

    if 0x0621 <= cp <= 0x064A:
        return (0, cp)  # core Arabic letters open the project
    arabic = (
        0x0600 <= cp <= 0x06FF
        or 0x0750 <= cp <= 0x077F
        or 0x08A0 <= cp <= 0x08FF
        or 0xFB50 <= cp <= 0xFDFF
        or 0xFE70 <= cp <= 0xFEFF
    )
    return (1 if arabic else 2, cp)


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
        glyph_order = list(font.getGlyphOrder())
        if not glyph_order:
            raise EngineError("FONT_INVALID", "الخط لا يحتوي على محارف.")
        if len(glyph_order) > MAX_GLYPHS:
            raise EngineError("FONT_TOO_LARGE", "عدد محارف الخط يتجاوز الحد المسموح.")
        order_names = set(glyph_order)

        # One editable slot per mapped, drawable Unicode character. Internal
        # records (.notdef, glyphNNNNN, hidden composites) are never slots, so
        # a font opens on its real characters instead of '?' placeholders.
        codepoints_by_name: dict[str, list[int]] = {}
        codepoint_to_name: dict[int, str] = {}
        for codepoint, glyph_name in cmap.items():
            cp = int(codepoint)
            name = str(glyph_name)
            if name not in order_names or not _drawable_codepoint(cp):
                continue
            codepoints_by_name.setdefault(name, []).append(cp)
            codepoint_to_name.setdefault(cp, name)
        for values in codepoints_by_name.values():
            values.sort()
        ordered_codepoints = sorted(codepoint_to_name, key=_arabic_first)
        if not ordered_codepoints:
            raise EngineError(
                "FONT_INVALID", "الخط لا يحتوي على محارف معيّنة Unicode قابلة للتحرير."
            )

        glyph_set = font.getGlyphSet()
        glyphs: list[dict[str, Any]] = []
        warnings: list[str] = []
        matrix = (scale, 0.0, 0.0, scale, 0.0, 0.0)
        skipped = len(glyph_order) - len(set(codepoint_to_name.values()))

        for cp in ordered_codepoints:
            glyph_name = codepoint_to_name[cp]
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

            points = codepoints_by_name.get(glyph_name, [cp])
            group = _group_for(cp)
            slot_id = f"font-U{cp:04X}"
            contours, segments = _count_path(preview_path)
            character_name = f"U+{cp:04X}"
            unicode_value = character_name
            findings: list[dict[str, str]] = []
            extras = [point for point in points if point != cp]
            if extras:
                extras_text = ", ".join(f"U+{point:04X}" for point in extras)
                findings.append(
                    {
                        "severity": "info",
                        "code": "FONT_ALT_UNICODES",
                        "slotId": slot_id,
                        "message": f"رموز إضافية تشير إلى هذا الحرف: {extras_text}",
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
                    "form": _form_for(cp, group),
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

        if skipped > 0:
            warnings.append(
                f"تم تجاهل {skipped} سجلاً داخلياً غير معيّن Unicode (مثل .notdef والمحارف المخفية)."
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

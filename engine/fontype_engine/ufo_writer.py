"""UFO-compatible intermediate source generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fontTools.pens.basePen import BasePen
from fontTools.pens.recordingPen import RecordingPen
from ufoLib2 import Font

from .naming import FontNaming, font_naming

ANCHOR_CLASSES_LIB_KEY = "org.fontype.anchorClasses"
ANCHOR_NAMES_LIB_KEY = "org.fontype.anchorNames"
SOURCE_LIB_KEY = "org.fontype.source"


@dataclass
class SourceGlyph:
    """One resolved glyph ready for UFO serialization."""

    name: str
    pen: BasePen
    width: float
    unicode_value: int | None = None
    anchors: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


def _notdef_pen() -> RecordingPen:
    pen = RecordingPen()
    pen.moveTo((60, 0))
    pen.lineTo((60, 600))
    pen.lineTo((460, 600))
    pen.lineTo((460, 0))
    pen.closePath()
    return pen


def _version_parts(value: str) -> tuple[int, int]:
    """Turn a designer-facing version such as ``1.030`` into UFO fields."""

    parts = str(value or "").strip().split(".")
    try:
        major = int(parts[0]) if parts else 1
    except ValueError:
        major = 1
    try:
        minor = int(parts[1]) if len(parts) > 1 else 0
    except ValueError:
        minor = 0
    return max(major, 0), min(max(minor, 0), 999)


def _name_records(names: FontNaming) -> list[dict[str, object]]:
    """Keep the designer-facing names in the compiled name table."""

    records: list[dict[str, object]] = []
    for name_id, value in (
        (1, names.family),
        (2, names.style),
        (4, names.full_name),
        (16, names.family),
        (17, names.style),
    ):
        if value:
            records.append(
                {
                    "nameID": name_id,
                    "platformID": 3,
                    "encodingID": 1,
                    "languageID": 0x409,
                    "string": value,
                }
            )
    return records


def _apply_font_naming(info: object, family_name: str, style_name: str) -> FontNaming:
    """Set both the visible names and the ASCII names required by CFF."""

    names = font_naming(family_name, style_name)
    info.familyName = names.family  # type: ignore[attr-defined]
    info.styleName = names.style  # type: ignore[attr-defined]
    info.openTypeNamePreferredFamilyName = names.ascii_family  # type: ignore[attr-defined]
    info.openTypeNamePreferredSubfamilyName = names.ascii_style  # type: ignore[attr-defined]
    info.postscriptFontName = names.postscript_name  # type: ignore[attr-defined]
    info.postscriptFullName = names.ascii_full_name  # type: ignore[attr-defined]
    info.openTypeNameRecords = _name_records(names)  # type: ignore[attr-defined]
    return names


def build_ufo(
    *,
    output_path: Path,
    upm: int,
    ascender: int,
    descender: int,
    family_name: str,
    style_name: str,
    glyphs: dict[str, tuple[Any, float, int | None]],
    features: str = "languagesystem arab dflt;\n",
) -> Path:
    font = Font()
    info = font.info
    _apply_font_naming(info, family_name, style_name)
    info.unitsPerEm = upm
    info.ascender = ascender
    info.descender = descender
    info.capHeight = int(upm * 0.7)
    info.xHeight = int(upm * 0.5)
    info.versionMajor = 0
    info.versionMinor = 1
    info.openTypeNameDesigner = "FONTYPE"
    info.openTypeOS2TypoLineGap = 0

    for name, (pen, width, unicode_value) in glyphs.items():
        glyph = font.newGlyph(name)
        glyph.width = int(round(width))
        if unicode_value is not None:
            glyph.unicode = unicode_value
        pen.replay(glyph.getPen())

    if ".notdef" not in font:
        glyph = font.newGlyph(".notdef")
        glyph.width = int(upm * 0.5)
        _notdef_pen().replay(glyph.getPen())

    font.features.text = features
    output_path.parent.mkdir(parents=True, exist_ok=True)
    font.save(output_path)
    return output_path


def build_source_ufo(
    *,
    output_path: Path,
    upm: int,
    metrics: dict[str, Any],
    family_name: str,
    style_name: str,
    glyphs: list[SourceGlyph],
    groups: dict[str, list[str]],
    metadata: dict[str, Any],
    features: str = "languagesystem arab dflt;\n",
    font_lib: dict[str, Any] | None = None,
) -> Path:
    """Write a project-derived UFO with metrics, anchors, groups and metadata.

    Anchor names are kept verbatim; attachment classes are preserved in the
    glyph lib so the shaping generator (Phase 4) does not have to guess them.
    """
    font = Font()
    info = font.info
    _apply_font_naming(info, family_name, style_name)
    info.unitsPerEm = upm
    info.ascender = int(round(float(metrics.get("ascender") or upm * 0.8)))
    info.descender = int(round(float(metrics.get("descender") or -upm * 0.25)))
    cap_height = metrics.get("capHeight")
    if cap_height is not None:
        info.capHeight = int(round(float(cap_height)))
    else:
        info.capHeight = int(upm * 0.7)
    info.xHeight = int(upm * 0.5)
    major, minor = _version_parts(str(metadata.get("version") or "1.000"))
    info.versionMajor = major
    info.versionMinor = minor
    info.openTypeNameDesigner = str(metadata.get("designer") or "FONTYPE")
    info.openTypeNameVersion = f"{major}.{minor:03d}"
    copyright_text = str(metadata.get("copyright") or "").strip()
    license_text = str(metadata.get("license") or "").strip()
    if copyright_text:
        info.copyright = copyright_text
    if license_text:
        info.openTypeNameLicense = license_text
    info.openTypeOS2TypoLineGap = 0

    for glyph_spec in glyphs:
        glyph = font.newGlyph(glyph_spec.name)
        glyph.width = int(round(glyph_spec.width))
        if glyph_spec.unicode_value is not None:
            glyph.unicode = glyph_spec.unicode_value
        glyph_spec.pen.replay(glyph.getPen())
        anchor_classes: dict[str, str] = {}
        anchor_names: dict[str, str] = {}
        for anchor in glyph_spec.anchors:
            original = str(anchor["name"])
            ufo_name = str(anchor.get("ufoName") or original)
            glyph.appendAnchor(
                {
                    "name": ufo_name,
                    "x": int(round(float(anchor["x"]))),
                    "y": int(round(float(anchor["y"]))),
                }
            )
            anchor_classes[original] = str(anchor.get("class") or original)
            anchor_names[ufo_name] = original
        if anchor_classes:
            glyph.lib[ANCHOR_CLASSES_LIB_KEY] = anchor_classes
            glyph.lib[ANCHOR_NAMES_LIB_KEY] = anchor_names
        if glyph_spec.metadata:
            glyph.lib[SOURCE_LIB_KEY] = dict(glyph_spec.metadata)

    if ".notdef" not in font:
        glyph = font.newGlyph(".notdef")
        glyph.width = int(upm * 0.5)
        _notdef_pen().replay(glyph.getPen())

    for group_name, members in groups.items():
        if members:
            font.groups[group_name] = list(dict.fromkeys(members))

    font.lib[SOURCE_LIB_KEY] = dict(metadata)
    if font_lib:
        for key, value in font_lib.items():
            font.lib[key] = value
    font.features.text = features
    output_path.parent.mkdir(parents=True, exist_ok=True)
    font.save(output_path)
    return output_path

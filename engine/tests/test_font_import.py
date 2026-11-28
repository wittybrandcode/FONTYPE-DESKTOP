import hashlib
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

from fontype_engine.commands import dispatch


def _rectangle(width: float, height: float):
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((width, 0))
    pen.lineTo((width, height))
    pen.lineTo((0, height))
    pen.closePath()
    return pen.glyph()


def _make_font(
    path: Path,
    upm: int = 1000,
    glyph_order: list[str] | None = None,
    cmap: dict[int, str] | None = None,
) -> None:
    builder = FontBuilder(upm, isTTF=True)
    order = glyph_order or [".notdef", "beh"]
    mapping = cmap or {0x0628: "beh"}
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap(mapping)
    builder.setupGlyf(
        {
            name: _rectangle(upm * 0.5, upm * 0.6)
            if name != ".notdef"
            else TTGlyphPen(None).glyph()
            for name in order
        }
    )
    builder.setupHorizontalMetrics({name: (upm * 0.6, 0) for name in order})
    builder.setupHorizontalHeader(ascent=int(upm * 0.8), descent=int(-upm * 0.2))
    builder.setupNameTable({"familyName": "Test Arabic", "styleName": "Regular"})
    builder.setupOS2(sTypoAscender=int(upm * 0.8), sTypoDescender=int(-upm * 0.2))
    builder.setupPost()
    builder.save(str(path))


def _import(params: dict) -> tuple[list[dict], list[dict]]:
    results: list[dict] = []
    errors: list[dict] = []
    dispatch(
        {"id": "font-import", "cmd": "import_font", "params": params},
        lambda _job, kind, data: (
            results.append(data) if kind == "result" else errors.append(data)
        ),
    )
    return results, errors


def test_import_font_reads_all_glyphs_without_touching_source(tmp_path):
    font_path = tmp_path / "sample.ttf"
    _make_font(font_path)
    before = font_path.read_bytes()

    results, errors = _import({"fontPath": str(font_path)})

    assert not errors
    result = results[0]
    assert result["ok"]
    assert result["fingerprint"] == "sha256:" + hashlib.sha256(before).hexdigest()
    assert result["familyName"] == "Test Arabic"
    assert result["styleName"] == "Regular"
    assert result["upm"] == 1000
    assert [glyph["glyphName"] for glyph in result["glyphs"]] == ["beh"]
    imported = result["glyphs"][0]
    assert imported["unicode"] == "U+0628"
    assert imported["group"] == "letters"
    assert imported["previewPath"].startswith("M")
    assert imported["contours"] == 1
    assert font_path.read_bytes() == before


def test_import_font_scales_uncommon_upm_to_project_unit(tmp_path):
    font_path = tmp_path / "scaled.otf"
    _make_font(font_path, upm=1024)
    # FontBuilder still writes a sfnt with TTF tables; the extension check is
    # independent of the internal table flavor.

    results, errors = _import({"fontPath": str(font_path)})

    assert not errors
    result = results[0]
    assert result["upm"] == 1000
    assert abs(result["glyphs"][0]["advanceWidth"] - 600) < 2
    assert any("1024" in warning for warning in result["warnings"])


def test_import_font_skips_unmapped_internal_glyphs_and_starts_arabic(tmp_path):
    """A font must open as its mapped characters, not .notdef/glyphNNNNN/'?'

    Regression for the working copy showing question marks and Latin junk
    before the Arabic letters of the source font.
    """
    font_path = tmp_path / "mixed.ttf"
    _make_font(
        font_path,
        glyph_order=[".notdef", "glyph00001", "A", "beh", "unmapped_alt"],
        cmap={0x0628: "beh", 0x0041: "A"},
    )

    results, errors = _import({"fontPath": str(font_path)})

    assert not errors
    result = results[0]
    names = [glyph["glyphName"] for glyph in result["glyphs"]]
    assert names[0] == "beh"
    assert "A" in names
    assert ".notdef" not in names
    assert "glyph00001" not in names
    assert "unmapped_alt" not in names
    assert all(glyph["unicode"] for glyph in result["glyphs"])
    assert any("تم تجاهل" in warning for warning in result["warnings"])


def test_import_font_rejects_unsupported_or_missing_files(tmp_path):
    wrong = tmp_path / "font.svg"
    wrong.write_text("<svg/>", encoding="utf-8")

    _, unsupported = _import({"fontPath": str(wrong)})
    _, missing = _import({"fontPath": str(tmp_path / "missing.ttf")})

    assert unsupported[0]["code"] == "FONT_FORMAT_UNSUPPORTED"
    assert missing[0]["code"] == "FONT_NOT_FOUND"

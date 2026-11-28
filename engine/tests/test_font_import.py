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


def _make_font(path: Path, upm: int = 1000) -> None:
    builder = FontBuilder(upm, isTTF=True)
    builder.setupGlyphOrder([".notdef", "beh"])
    builder.setupCharacterMap({0x0628: "beh"})
    builder.setupGlyf(
        {
            ".notdef": TTGlyphPen(None).glyph(),
            "beh": _rectangle(upm * 0.5, upm * 0.6),
        }
    )
    builder.setupHorizontalMetrics({".notdef": (upm * 0.5, 0), "beh": (upm * 0.6, 0)})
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
    assert [glyph["glyphName"] for glyph in result["glyphs"]] == [".notdef", "beh"]
    imported = result["glyphs"][1]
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
    assert abs(result["glyphs"][1]["advanceWidth"] - 600) < 2
    assert any("1024" in warning for warning in result["warnings"])


def test_import_font_rejects_unsupported_or_missing_files(tmp_path):
    wrong = tmp_path / "font.svg"
    wrong.write_text("<svg/>", encoding="utf-8")

    _, unsupported = _import({"fontPath": str(wrong)})
    _, missing = _import({"fontPath": str(tmp_path / "missing.ttf")})

    assert unsupported[0]["code"] == "FONT_FORMAT_UNSUPPORTED"
    assert missing[0]["code"] == "FONT_NOT_FOUND"

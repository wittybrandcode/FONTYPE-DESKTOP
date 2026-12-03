"""Safe PostScript/file naming for designer-facing font names.

Arabic family and style names are valid in the ``name`` table but cannot be
encoded in the PostScript strings that fontmake writes into CFF. This module
derives a deterministic ASCII identity for the UFO path, PostScript name and
CFF metadata while the human-facing names stay verbatim.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

ARABIC_TO_LATIN = {
    "ا": "a",
    "أ": "a",
    "إ": "a",
    "آ": "a",
    "ء": "a",
    "ؤ": "w",
    "ئ": "y",
    "ى": "y",
    "ة": "h",
    "ب": "b",
    "ت": "t",
    "ث": "th",
    "ج": "j",
    "ح": "h",
    "خ": "kh",
    "د": "d",
    "ذ": "dh",
    "ر": "r",
    "ز": "z",
    "س": "s",
    "ش": "sh",
    "ص": "s",
    "ض": "d",
    "ط": "t",
    "ظ": "z",
    "ع": "a",
    "غ": "gh",
    "ف": "f",
    "ق": "q",
    "ك": "k",
    "ل": "l",
    "م": "m",
    "ن": "n",
    "ه": "h",
    "و": "w",
    "ي": "y",
    "پ": "p",
    "چ": "ch",
    "ژ": "zh",
    "گ": "g",
    "ڤ": "v",
}

WINDOWS_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "COM1",
    "COM2",
    "COM3",
    "COM4",
    "COM5",
    "COM6",
    "COM7",
    "COM8",
    "COM9",
    "LPT1",
    "LPT2",
    "LPT3",
    "LPT4",
    "LPT5",
    "LPT6",
    "LPT7",
    "LPT8",
    "LPT9",
}

MAX_POSTSCRIPT_NAME = 63


@dataclass(frozen=True)
class FontNaming:
    """ASCII-safe identifiers plus the original designer-facing names."""

    family: str
    style: str
    full_name: str
    postscript_name: str
    ascii_family: str
    ascii_style: str
    ascii_full_name: str


def _ascii_chars(value: str) -> str:
    pieces: list[str] = []
    for character in value:
        if character.isascii() and character.isalnum():
            pieces.append(character)
        elif character.isspace():
            pieces.append(" ")
        elif character in ARABIC_TO_LATIN:
            pieces.append(ARABIC_TO_LATIN[character])
        # Diacritics, tatweel and other scripts are deliberately dropped.
    return re.sub(r"\s+", " ", "".join(pieces)).strip()


def _compact(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", value)


def _fit(name: str, style: str) -> str:
    name = re.sub(r"[^A-Za-z0-9-]", "", name).strip("-")
    style = re.sub(r"[^A-Za-z0-9-]", "", style).strip("-")
    if not name:
        name = "Fontype"
    if style and len(name) + len(style) + 1 > MAX_POSTSCRIPT_NAME:
        name = name[: max(1, MAX_POSTSCRIPT_NAME - len(style) - 1)].rstrip("-")
    combined = f"{name}-{style}" if style else name
    combined = combined[:MAX_POSTSCRIPT_NAME].rstrip("-")
    if combined[0].isdigit() or combined.upper() in WINDOWS_RESERVED:
        combined = f"Fontype-{combined}"[:MAX_POSTSCRIPT_NAME].rstrip("-")
    return combined


def font_naming(family_name: str, style_name: str) -> FontNaming:
    """Resolve ASCII-safe names without changing the displayed Arabic names."""

    family = str(family_name or "").strip() or "FONTYPE"
    style = str(style_name or "").strip() or "Regular"
    ascii_family = _ascii_chars(family) or "Fontype"
    ascii_style = _ascii_chars(style) or "Regular"
    ascii_full_name = f"{ascii_family} {ascii_style}".strip()

    ps_family = _compact(ascii_family)
    ps_style = _compact(ascii_style)
    has_non_ascii = any(ord(character) > 127 for character in family + style)
    if has_non_ascii:
        digest = hashlib.sha1(f"{family}\x00{style}".encode("utf-8")).hexdigest()[:6]
        ps_family = f"{ps_family or 'Fontype'}-{digest}"

    return FontNaming(
        family=family,
        style=style,
        full_name=f"{family} {style}".strip(),
        postscript_name=_fit(ps_family, ps_style),
        ascii_family=ascii_family,
        ascii_style=ascii_style,
        ascii_full_name=ascii_full_name,
    )

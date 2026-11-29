from fontype_engine.naming import MAX_POSTSCRIPT_NAME, font_naming


def test_english_names_keep_existing_postscript_style():
    names = font_naming("My Brand New Font", "Bold")
    assert names.family == "My Brand New Font"
    assert names.style == "Bold"
    assert names.postscript_name == "MyBrandNewFont-Bold"
    assert names.ascii_full_name == "My Brand New Font Bold"


def test_arabic_names_stay_visible_and_get_ascii_identity():
    names = font_naming("خطي الجديد", "عريض")
    assert names.family == "خطي الجديد"
    assert names.style == "عريض"
    assert names.full_name == "خطي الجديد عريض"
    assert names.postscript_name == "khtyaljdyd-396c79-aryd"
    assert names.ascii_family == "khty aljdyd"
    assert names.ascii_style == "aryd"


def test_unsupported_scripts_get_bounded_fallback_name():
    names = font_naming("日本語のフォント", "Regular")
    assert names.postscript_name.startswith("Fontype-")
    assert len(names.postscript_name) <= MAX_POSTSCRIPT_NAME
    assert all(character.isascii() for character in names.postscript_name)

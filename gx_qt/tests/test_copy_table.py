"""The one string table (gx_qt/copy.py): every string that claims to be the app's is still the app's, character for character."""
import importlib
from pathlib import Path

from gx_qt import copy

ROOT = Path(__file__).resolve().parents[2]


def _app_text_ok(entry):
    if entry.source.startswith("computed:"):
        return True                                              # built by the app from constants; covered by the screen tests
    src = entry.source.split(" (")[0]
    path, _, name = src.partition(":")
    if name and "." not in name and "[" not in name:
        module = importlib.import_module(path.replace("/", ".").removesuffix(".py"))
        return getattr(module, name) == entry.text
    if name and "[" in name:                                     # NAME[i] or NAME[i][j]
        module = importlib.import_module(path.replace("/", ".").removesuffix(".py"))
        base = name.split("[")[0]
        value = getattr(module, base)
        for part in name[len(base):].strip("[]").split("]["):
            value = value[int(part)] if part.isdigit() else value[part.strip("'")]
        return value == entry.text
    if name.endswith(".meta"):
        module = importlib.import_module(path.replace("/", ".").removesuffix(".py"))
        return getattr(getattr(module, name.split(".")[0]), "meta") == entry.text
    import re

    source = (ROOT / path).read_text(encoding="utf-8")
    source = re.sub(r'"\s*\n\s*"', "", source)                   # implicit concatenation of adjacent literals
    return entry.text in source                                  # a literal in the app source, quoted verbatim


def test_every_app_string_is_still_the_apps():
    bad = [(e.key, e.source) for e in copy.TABLE.values() if e.kind in (copy.APP, copy.PRIVACY_APP) and not _app_text_ok(e)]
    assert bad == []


def test_privacy_strings_record_the_canvas_alternative_and_never_show_it():
    for e in copy.TABLE.values():
        if e.kind == copy.PRIVACY_APP:
            assert e.canvas and e.canvas != e.text, e.key
            assert copy.t(e.key) == e.text


def test_the_two_new_never_recorded_rows_are_not_shown():
    shown = {e.text for e in copy.TABLE.values()}
    assert not shown & set(copy.NOT_ADDED)


def test_every_fixture_view_model_uses_only_known_keys():
    from gx_qt import fixtures, vm

    for fx in fixtures.FIXTURES:
        vm.build(fixtures.snapshot_for(fx))        # a missing key raises KeyError

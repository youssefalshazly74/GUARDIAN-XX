"""UI refinement 2026-11-17 (owner brief): the details and recovery forms in titled groups, the new labels, and the layout rules.
Presentation only: the same fields, in the same order, with the app's own values, errors and validation."""
import re
from pathlib import Path

import pytest

from gx_qt import copy, fixtures, vm

QML = Path(__file__).resolve().parents[1] / "qml"


def _ids(form):
    return [f["id"] for f in form if not f.get("isHead")]


@pytest.mark.parametrize("fx", ["06", "07", "08", "09"])
def test_the_groups_hold_every_field_once_in_the_original_order(fx):
    model = vm.build(fixtures.snapshot_for(fx))
    grouped = [cell["id"] for s in model["sections"] for row in s["rows"] for cell in row]
    assert grouped == _ids(model["form"])
    # each grouped field is the very map the flat form carries (value, error, helper: the app's own)
    flat = {f["id"]: f for f in model["form"] if not f.get("isHead")}
    for s in model["sections"]:
        for row in s["rows"]:
            for cell in row:
                assert cell == flat[cell["id"]]


def test_the_details_groups_and_their_titles():
    model = vm.build(fixtures.snapshot_for("06"))
    assert [s["heading"] for s in model["sections"]] == [copy.t("sec_personal"), copy.t("sec_account")]
    assert [[[c["id"] for c in row] for row in s["rows"]] for s in model["sections"]] == \
        [[["name"], ["age", "work"]], [["email"], ["password"], ["confirm"]]]
    assert model["formNote"] == copy.t("form_all_required")


def test_all_fields_are_required_is_what_the_app_checks():
    """The note may say so only because every one of the six checks rejects an empty field."""
    from agent.src.app import validation as V

    assert V.full_name_error("") and V.age_error("") and V.work_background_error("") and V.email_error("")
    assert V.password_error("", "", "") and V.confirm_error("x", "")


def test_new_labels_are_refine_entries_never_privacy():
    keys = ("sec_personal", "sec_account", "form_all_required")
    for k in keys:
        assert copy.TABLE[k].kind == copy.REFINE
    assert all(e.kind != copy.REFINE or e.key in keys for e in copy.TABLE.values())


def test_errors_still_appear_only_from_the_app():
    """The empty form shows no error; the error fixture shows exactly the app's messages."""
    empty = vm.build(fixtures.snapshot_for("06"))
    assert not any(f["error"] for f in empty["form"])
    failed = vm.build(fixtures.snapshot_for("07"))
    snap = fixtures.snapshot_for("07")
    page = snap["setup"]["page"]
    assert {f["id"]: f["error"] for f in failed["form"]} == {k: page[k]["error"] for k in ("name", "age", "work", "email", "password", "confirm")}


def test_no_shape_inside_any_scrolling_page():
    """A Shape is not clipped by the software renderer (a chevron showed through the footer): everything that can scroll (the
    setup sheets, Settings and About, and the blocks they contain) draws its icons with Glyph (an image) or rectangles. A file
    that scrolls is one with a Flickable, plus every component placed inside one."""
    inside = ("Field.qml", "FormSections.qml", "FlowBanner.qml", "CheckBox.qml", "AgreeBlock.qml", "AgreementDoc.qml", "GapBox.qml",
              "SigninBlock.qml", "SessionsBlock.qml", "ReviewBlock.qml", "Switch.qml", "LinkBtn.qml", "GxRich.qml")
    scrolling = [p.name for p in QML.glob("*.qml") if "Flickable" in p.read_text(encoding="utf-8")]
    assert {"FlowScreen.qml", "SetupScreen.qml", "Side.qml"} <= set(scrolling)
    for name in set(scrolling) | set(inside):
        assert not re.search(r"\bShape\s*\{", (QML / name).read_text(encoding="utf-8")), name


def test_no_continuous_animation_was_added():
    """Owner decision 2: stepped animation only. The refinement adds no Behavior, animation or transition."""
    for path in QML.glob("*.qml"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"\b(Behavior|NumberAnimation|ColorAnimation|PropertyAnimation|SmoothedAnimation|SpringAnimation|Transition)\b", text), path.name

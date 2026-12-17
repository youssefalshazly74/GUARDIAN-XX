# UI refinement, 2026-11-17 (owner brief "GuardianX desktop UI/UX professional refinement" + "check full screen")

Branch `redesign/qt-build`, local commits only, nothing pushed. Installer: **build 6** (section 6; build 5 superseded).

## 1. What you will see differently

| Screen | Before | Now |
|---|---|---|
| 00 Welcome | Pip's bubble pinned to the top of the window, Pip pinned to the bottom: the gap grew with the window | Bubble a fixed gap above Pip, tail pointing at him; text and art are one composition, centred, max 1040 px |
| 04/05 Study agreement (and 55/56 re-consent) | Content left-aligned, box narrower than the banner, fixed 230 px box | Centred 800 px column; banner, box, version and tick box share both edges; box grows with the window (whole page visible at 1366x768 and larger); reading type (15/24 px, semibold headings, hanging bullets) |
| 05 Agree without the tick | At 878x618 the message appeared below the visible area: nothing seemed to happen | Focus goes to the tick box and the box and message are scrolled into view |
| 06/07 Your details | Six stacked boxes, 520 px, left | Two titled groups (Personal information / Account details), title column beside the fields, age and work background side by side, Windows-style boxes, "All fields are required." |
| 07 Errors | Errors shown, focus stayed where it was | Same messages from the app, at the same time (Continue); focus goes to the first problem and it is scrolled into view |
| 08/09 Recovery questions | Stacked | Same grouped layout (Question 1-3) |
| All setup steps | Header, heading and buttons at the window edges | Same centred column on every step; footer buttons line up with it |
| Home, Settings, About at full screen | Navigation, state word, Pip and actions at the far edges | One centred 1040 px column (no change below about 1180 px) |
| Desktop / Start-menu shortcut, installer, taskbar | Old green shield | The redesign's app icon |

Three bugs fixed on the way: (1) typing in a setup field lost the keyboard focus (and the characters after it) whenever the window
updated, about every 200 ms of typing: every typed character updates the view model and the form's fields were rebuilt; the
fields now follow only the form's structure and read their data by id (the same pattern was in the form before this work, so
build 4 most likely had it; build 5 had it; build 6 is fixed). (2) A dropdown chevron and other vector icons showed through the
footer (or the Settings band) when the page scrolled (the software renderer does not clip Qt Shapes); now every icon inside a
scrolling page is an image or rectangles. (3) At the default size the agreement's "tick the box" message appeared below the
visible area.

Wording: no consent, agreement or privacy text changed. Pip's words, the draft banner, the version line, the gap boxes and every
field label, helper and error message are the app's own. New strings (kind "refine" in `gx_qt/copy.py`): "Personal
information", "Account details", "All fields are required." (true: each of the app's six checks rejects an empty field; tested).

## 2. Design decisions

* Framework: PySide6 / Qt Quick (software renderer), not WinUI: the WinUI and frontend-design plugins do not apply; nothing was
  installed. Windows guidance applied: text boxes with a 1 px border and darker bottom edge, accent bottom edge on focus, focus
  rings only for keyboard use, 4 px control radius, 8 px spacing grid, Segoe UI Variable type ramp.
* Tokens in `gx_qt/qml/Theme.qml`: column widths (wizardMax 800, appMax 1040, padding 48), spacing scale 4-40, type scale
  (12/13/14.667/18), field metrics and states (rest, hover, focus, disabled, error), surfaces.
* One column rule instead of per-screen margins: centred, capped, never narrower than the padding allows; the window's own
  bands (dark stage, status band, progress bar) still span the window.
* The agreement box height comes from the window's height (never from the page's own height, which depends on it).
* No animation added (owner decision 2); hover and focus change instantly; icons are painted once.
* Validation timing is unchanged (errors on Continue, as the app does). Checking a field when it loses focus would be new app
  logic; not done.

## 3. Components

New: `Glyph.qml` (a small vector icon painted into an image: clipped like any item), `FormSections.qml` (titled field groups,
wide / narrow). Reworked: `Field.qml`, `AgreeBlock.qml`, `AgreementDoc.qml` (reading mode), `Welcome.qml`, `FlowScreen.qml`,
`SetupFooter.qml`, `SetupScreen.qml`, `FlowBanner.qml`, `CheckBox.qml`, `GapBox.qml`, `Home.qml`, `Side.qml`, `Theme.qml`.
Python: `gx_qt/vm.py` (groups for 06-09), `gx_qt/copy.py` (3 strings), `gx_qt/engine.py` (window icon).

## 4. What was actually tested

| Test | Result |
|---|---|
| Qt test suite (`gx_qt/tests`, incl. real-shell walks, exit codes, policy, copy table, 20 new tests) | 74 passed |
| Agent tests that read the installer script, the packaging and the pinned icon | 135 passed (69 + 66) |
| Real setup walk with real mouse clicks and key presses, screen 00 to Home, throwaway profile (`devtools/qt_build/walk_setup.py`) | 43/43 checks at maximized 1440x830, 878x618 and 638x478: Start, Back/Continue, progress 1-10, agreement refused without the tick and the message on screen, ticking keeps the agreement's scroll position, errors only after Continue, focus to the first problem, Tab order, typing across window updates keeps the focus and every character (failed before the fix), every typed value reaches the app, every field visible above the footer while typing, password checklist, Show/Hide |
| Every screen rendered at 878x618 and 638x478 before and after, pixel-compared | screens not in the brief: identical, or icon antialiasing only (< 0.15 % of pixels) |
| Every screen rendered maximized (1440x830 at 200 %) | 0 QML warnings; reviewed |
| Key screens at 1366x768, 1536x960, 1920x1080; maximized at 100 %, 125 %, 150 % (Qt scale factor) | 0 QML warnings; reviewed |
| Installer build 5 | see section 6 |
| Frozen smoke (a throw-away copy of the real spec: the trimmed Qt the installer ships) with the refined screens 00, 04, 05, 07, 09, 55 added to Home, Settings, dialog 41 and the tray menu | 10/10 screens at the expected size, 0 QML warnings. Loaded: the same Qt DLLs as build 4 (no TLS plugin, no libssl) plus `libcrypto-3.dll`, which is Python's own hashing library (the setup screens' builders import the app's setup code) |

Not tested: a real change of the Windows display-scaling setting (emulated with Qt's scale factor on this 200 % screen); the
Phase 8 CPU/RAM gate was not re-run (no animation added; static icons); screen readers.

## 5. Pixel-fidelity rule (owner decision 4)

The brief asks for a different design, so these screens now depart from the canvas on purpose: 00, 04/05, 06-09, 55/56, and the
dialogs drawn over them (44, 45). Every other screen still matches the previous build (section 4). To return a screen to the
canvas, revert its commit: welcome `30098f7`, setup wizard `d249d90` (and the typing fix `6a4be4b` that builds on it), Home/Settings/About
`8eb4629`, icon `dd93b2d`.

## 6. Build 6 (build 5 superseded)

`release/0.3.0-rc.5.build6/installer/GuardianX_Setup_v0.3.0-rc.5.exe`, 34,685,465 bytes, SHA-256
`19821bffb4efc79697a193d2dc9951c2f88e34e6ac8027cee60e42c44b803816`, from commit `6a4be4b` (`build_dev.py --build 6`): package_check
PASS; manifest signed with the owner's development key and verified (1,277 files); modified exe, deleted DLL and planted DLL each
refused; Inno Setup. The icon extracted from the built `GuardianX.exe` and from the installer is the new mark (build 4's was
the old green shield). Frozen smoke of this code: 10/10 screens, 0 QML warnings. Not Authenticode-signed; internal development
build, not for participants. Build 5 (`cc56b29e…c84f`, from `64b0f18`) had the typing bug and build 4 the old design: both
superseded (folders renamed `-SUPERSEDED`, files unchanged). After installing over an older copy, Windows may show the old shortcut icon
until its icon cache refreshes (sign out and in).

## 7. Remaining

* The icon next to the clock (tray) is still the earlier approved green shield (`agent/src/ui/design/brand.py`, pinned by
  `test_stage45_screens`); the redesign has Pip tray icons (`redesign/assets/pip-tray-icons-32px.png`). Switching is the owner's call.
* Home's lower half is mostly empty at full screen: the canvas design (state band, one action row); not redesigned.
* `agent/tests/test_stage45_screens.py` pins `agent/installer/icon.ico` (the UXD-2 mark). That file is unchanged and still used by
  the old window; the program and installer now use `guardianx_app.ico`. The test was not edited.
* Screenshots: `screens_1366x768/`, `screens_maximized_1440x830/`, `before_after_1366x768_*.png` in this folder.

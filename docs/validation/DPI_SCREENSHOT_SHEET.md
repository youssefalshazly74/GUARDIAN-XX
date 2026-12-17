# TASK C — display scaling verification sheet (12 surfaces × 3 scalings = 36 shots)

Run this **in the VM, on the installed build**, immediately after Task A's install step and
before the uninstall step. Then the screenshots carry the same build SHA-256 as the install
evidence, which is what the closure checklist asks for.

**Use a fictional identity only.** Never a real password, never a real security answer.
Suggested: `Test Participant` / age `24` / field `Student` / `test.participant@example.invalid`.
Password: anything ≥ the minimum; it stays masked in every shot.

## Changing scaling in the VM

Settings → System → Display → Scale → 100% / 125% / 150%.
**Sign out and back in after each change.** Tk reads DPI awareness once per process; a wizard
already running will not re-layout, and a shot taken without signing out proves nothing.

Record `LogPixels` at each scaling with:
```powershell
(Get-ItemProperty 'HKCU:\Control Panel\Desktop' -Name LogPixels).LogPixels   # 96 / 120 / 144
```

## What counts as a pass, per shot

1. The **primary button** (Continue / Confirm & Enroll / Finish) is visible inside the window.
2. Every **input** is reachable — directly, or by scrolling the card. The scrollbar appears only
   where content overflows.
3. No text is **clipped** at its box edge, and no label is truncated with `…`.
4. No **traceback**, internal path, or secret anywhere on screen.
5. The **window icon** is the GuardianX shield, not the Tk feather.

Anything failing 1–4 is a MATERIAL BLOCKER: record the shot and stop, it needs a fix.
Item 5 failing alone is COSMETIC-FUTURE.

## The 36 shots

File naming: `dpi<scale>_<nn>_<screen>.png` — e.g. `dpi125_06_account.png`.
Repeat all 12 at each of 100, 125, 150.

| ## | Screen | How to reach it | Look hardest at |
|----|--------|-----------------|-----------------|
| 01 | Splash | launch GuardianX, unenrolled | study name is the *anomaly-detection* study |
| 02 | Startup Preference | Continue from 01 | checkbox + both buttons visible |
| 03 | Welcome | Continue from 02 | no "encrypted" claim about the buffer |
| 04 | Instructions | Continue from 03 | full disclosure text not clipped |
| 05 | Consent | Continue from 04 | **Continue disabled until the box is ticked** |
| 06 | Account | tick consent, Continue | **Password + Confirm both present** (Blocker 2) |
| 07 | Security Questions | fill 06, Continue | **all three answer fields reachable** (Blocker 2) |
| 08 | Review | fill 07, Continue | **Confirm & Enroll visible** (Blocker 1); no password shown |
| 09 | Session Instructions | confirm on 08 | tray state + Pause described |
| 10 | Ready | Continue from 09 | Finish visible |
| 11 | Settings dialog | tray icon → Settings | window icon + Save/Cancel visible |
| 12 | Tray icon + menu | right-click the tray icon | **shield, not a placeholder circle** (Blocker 3) |

## Plus the validation states (§3.5(b) requires at least one; capture all four at 100%)

| File | How to produce |
|------|----------------|
| `err_01_consent_ungated.png` | Consent screen, box unticked, press Continue |
| `err_02_short_password.png` | Account, password below the minimum, Continue |
| `err_03_password_mismatch.png` | Account, Confirm ≠ Password, Continue |
| `err_04_duplicate_answers.png` | Security Questions, same answer three times, Continue |

Each must show a **plain message**, no traceback, no internal path.

## Also capture for Task A (install evidence, not scaling)

| File | What |
|------|------|
| `inst_01_exe_icon.png` | `%LOCALAPPDATA%\Programs\GuardianX` in Explorer, large icons — exe shows the shield |
| `inst_02_startmenu.png` | Start Menu entry showing the shield |
| `inst_03_taskbar.png` | running app pinned to the taskbar **via the Windows prompt, by hand** |
| `inst_04_tray.png` | tray icon at rest |
| `inst_05_uninstall_entry.png` | Settings → Apps → Installed apps, GuardianX row |
| `inst_06_after_uninstall.png` | same list after uninstall, GuardianX gone |

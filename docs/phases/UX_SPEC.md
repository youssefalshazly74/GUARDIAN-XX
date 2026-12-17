# UX_SPEC — complete product specification (HARD GATE 1)

STATUS: NOT STARTED — Step 9. No screen code may be written until this document has
(a) a PRODUCT/UX review with zero MATERIAL findings and (b) explicit user approval.

Approved inputs already fixed by user decisions (2026-10-08):
- D1: one Full Name field (`full_name`), PLAN §7 validation.
- D2: Review shows each recovery question + "Answer set ✓" + Edit; no answers on Review;
  answers visible (unmasked) only while being entered.
- D3: password ≥10 characters, ≥1 number, ≥1 symbol; requirements shown before/during entry.
- D4: no participant-facing code identifiers; plain-language feature descriptions.
- D6: Startup Preference is screen 8, after Review; flow stays 10 screens.
- D5 (Home/process model) is DEFERRED — Home's behaviour section depends on the ADR.

Required sections (PLAN §5 step 9): journey; layout (shell, Home, Settings, sizes, scroll
rules); typography; colour tokens (text contrast ≥4.5:1); 4/8 spacing; components with all
states; keyboard (Tab order, Enter = primary, visible focus); every error/validation
message verbatim + failure dialogs; full copy deck incl. Home, Settings, tray menu,
tooltips; banned-term list; iconography (brand mark, UI icons, tray glyph 16/24/32 per
state); DPI 100/125/150; annotated wireframe per surface; conformance table.

## Interim copy shipped by the fix loop (2026-10-08) — to be superseded at Gate 1
- Ready button: "Finish" (was "Finish & Open GuardianX" — false; OI-01).
- Ready body: GuardianX keeps running with no window; shield in the notification area; click ^ to
  show hidden icons; right-click to start/end a session.
- One notification after a launch that completed onboarding ("GuardianX is running").
- Second-launch box: "GuardianX is already running. If the GuardianX setup window is still open,
  please finish it there. Otherwise … ^ … right-click …".
- Refused second wizard: "The GuardianX setup window is already open. Please finish setting up
  GuardianX in that window."
These are interim (D5 deferred) and must be rewritten in the Gate-1 copy deck.

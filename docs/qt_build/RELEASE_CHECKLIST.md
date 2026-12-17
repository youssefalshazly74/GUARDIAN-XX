# Release checklist: what only the owner can do

Nothing here was done by the assistant. Participant distribution stays NOT authorised (CLAUDE.md); this list is for the new UI only.

| # | Item | Why only you | Where |
|---|---|---|---|
| 1 | The real Windows **sign-out / shut down / restart** test of the integrated build (window open, hidden, session measuring, paused, none) | a real sign-out ends the assistant's own session | `SIGNOUT_TEST_STEPS.md` |
| 2 | **Agreement text approval**: the window shows CONSENT_TEXT unchanged (parsed by its numbered headings, `gx_qt/agreement.py`), with the draft banner and DRAFT_LABEL; the text is still the illustrative draft | consent text and its approval belong to the study team / supervisor | `B2_REVIEW.md`, screens 04/05/41/55/56 |
| 3 | The **"never recorded" wording**: the canvas adds two rows ("The names of your apps or windows, or the websites you visit", "Exactly where you click — only which of the 100 squares"); they are NOT shown (your decision) | privacy meaning | `gx_qt/copy.py` `NOT_ADDED`, screens 03 and 37 |
| 4 | The **"no network code" wording**: the program sends nothing (true), but the package now contains Qt's network library (loaded by Qt Quick, never used for a connection) | privacy meaning | `NO_NETWORK_WORDING.md` |
| 5 | Every **privacy/consent string** where the canvas words it differently: the app's wording is shown; switching any of them to the canvas wording needs supervisor approval (one line each in `gx_qt/copy.py`) | privacy meaning | `STRING_TABLE.md` (kind "privacy-app") |
| 6 | ~~Flip the default~~ **Done 2026-11-16 on your approval** for the packaged program (commit `edd5867`; `GX_UI=old` = old window; revert the commit to undo). A source run still defaults to the old window | your decision 5 | `agent/src/main.py` AppShell forwarder |
| 7 | ~~Signing~~ **Done 2026-11-16 on your approval**: builds 2-4 signed with your development key (the key was used only by `build_dev.py`) | the key is yours | `release/WHICH_FOLDER_IS_WHICH.txt` |
| 8 | The **B2 consent-screen review** comments, if any | your review | `B2_REVIEW.md` |
| 9 | **Install** `release/0.3.0-rc.5.build6/installer/GuardianX_Setup_v0.3.0-rc.5.exe` (SHA-256 `19821bff…3816`; builds 4 and 5 superseded 2026-11-17) on a test account or with throwaway data. On an account that already has GuardianX the window opens at re-consent or Home, not at setup; the whole setup shows on a Windows account without GuardianX data. If the desktop shortcut still shows the old icon after installing, that is Windows' icon cache (sign out and in) | installing is yours | `BUILD_REPORT.md`, `refine_20261117/REFINEMENT_REPORT.md` |
| 10 | The **official Phase 8 gate** on the installed build 6 with the new window (`phase8_perf_gate.py preflight`, then `run --official --attest-session-active --attest-human-input --duration-s 630`, window visible, you typing and using the mouse) | it needs your attestation of human input; the source-run measurement (Step 2) passed at 1.494 % / 129.3 MB | `agent/tools/phase8_perf_gate.py` docstring, `MEMORY_REPORT.md` |

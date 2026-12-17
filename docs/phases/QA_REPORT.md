# QA_REPORT — test ledger, mutation log, suite results

## Suite command (Appendix C, no real OS hooks)
```
PYTHONDONTWRITEBYTECODE=1 HOME=<fakehome> USERPROFILE=<fakehome> \
PYTHONPATH=<scratchpad containing nohook_plugin.py> \
python -m pytest agent/tests -q --no-header -p no:cacheprovider -p nohook_plugin
```
nohook_plugin.py lives in the session scratchpad
`C:\Users\SEIFAL~1\AppData\Local\Temp\claude\C--Users-seif-alaa\0e5cb1c8-02f3-4c59-9ccb-8d5af35d5c41\scratchpad`.

## Suite results
| Date | Step | Result | Notes |
|---|---|---|---|
| 2026-10-08 | baseline (before Step 2) | 480 passed, 4 warnings, 51.75 s | `{'keyboard': 42, 'mouse': 25}` inert listeners; 0 `__pycache__` after |
| 2026-10-08 | Step 2 (F1) | 485 passed, 4 warnings, 50.87 s | +5 new tests; same inert-listener counts; 0 `__pycache__` |
| 2026-10-08 | Step 3 (F3) | 485 passed, 1 xfailed, 4 warnings, 52.22 s | +1 strict-xfail (OI-02 known defect); inert listeners `{'keyboard': 44, 'mouse': 27}` (+2/+2 from F3's two sessions); 0 `__pycache__` |

## Tests added
- Step 2: `agent/tests/test_lifecycle_diagnostics.py` (7eafa3173625)
  - `test_process_start_is_logged_first_with_the_paths_in_use_and_exit_is_logged`
  - `test_enrolled_path_logs_every_transition_in_order`
  - `test_onboarding_closed_without_enrolling_is_logged_and_exits_cleanly`
  - `test_settings_child_spawn_is_logged_without_waiting`
  - `test_an_unexpected_error_still_logs_the_exit`

- Step 3: `agent/tests/test_duplicate_collection.py` (851161c8856e)
  - `test_two_agents_on_one_buffer_cannot_both_collect` — states the correct invariant;
    `xfail(strict=True)` because the defect exists (OI-02). Observed under `--runxfail`:
    `collectors running=[True, True], active local sessions=2`. Strict: an unexpected pass
    fails the suite. Marker to be removed only with the Step 6 fix, when the regression
    test drives this invariant through the real guard (ledger entry required then).

## Known-defect markers in the suite
| Test | Marker | Item | Remove when |
|---|---|---|---|
| test_duplicate_collection.py::test_two_agents_on_one_buffer_cannot_both_collect | xfail strict | OI-02 | Step 6 (L1) lands and is proven |

## Test-change ledger (every changed assertion: old → new → requirement)
(none — no existing assertion changed in Steps 1–2)

## Mutation log
Previous Phase 2 battery: 13/13 caught (2026-09-16).

| ID | Date | Mutation (main.py) | Result | Restored hash |
|---|---|---|---|---|
| M-F1a | 2026-10-08 | `_lifecycle` returns before writing (diagnostics silenced = pre-F1 behaviour) | CAUGHT — 5 failed | 034dbef03c1b ✓ |
| M-F1b | 2026-10-08 | `process exit` line removed | CAUGHT — 4 failed | 034dbef03c1b ✓ |
| M-F1c | 2026-10-08 | `child exited` line removed | CAUGHT — 2 failed | 034dbef03c1b ✓ |
| M-F1d | 2026-10-08 | start line logs a recomputed home path instead of the DB path in use | CAUGHT — 1 failed | 034dbef03c1b ✓ |

## Fix loop 2026-10-08 (detail: FIX_VERIFICATION_LOG.md)
| Point | Suite |
|---|---|
| before loop | 485 passed + 1 strict xfail |
| Phase B (F1–F5) | 510 passed, 0 xfailed |
| Phase D corrections | 518 passed |
| Phase E corrections | 524 passed |
| Phase F corrections (final) | **528 passed, 0 xfailed**, 4 warnings (pre-existing Pillow), inert `{'keyboard': 49, 'mouse': 32}` |

New test files: test_no_platform_shell_out.py, test_single_instance.py, test_end_session.py,
test_installer_script.py, test_finish_flow.py. Main-agent mutation batteries: Phase B 20 mutants
(F1 3, F2 3, F3 5, F4 4, F5 6 — incl. one mis-applied and re-applied), Phase D 12 (+1 invalid
syntax mutant NOT counted, re-done validly), Phase E 6, Phase F 6 — all CAUGHT, all restores
SHA-256-identical. Independent subagent mutations: every surviving mutant it found (Phase C 4,
Phase D 2+, Phase E 2) was turned into a test and is now caught.

### Test-change ledger (fix loop)
| Test | Old | New | Requirement |
|---|---|---|---|
| test_duplicate_collection.py | strict-xfail, two TrayApps on one buffer (bypassed main.run) | same invariant (≤1 collector, ≤1 active session) via two real main() runs + real mutex; passes | OI-02 plan: marker removed only when driven through the real guard |
| conftest.py | — | every test gets unique agent/settings/onboarding mutex names; acquired handles released | tests must never take the real lock |
| fakes in test_lifecycle_diagnostics / test_single_instance / test_duplicate_collection | `run(self)` | `run(self, announce=None)` | mirror TrayApp.run's new signature; no assertion changed |
| test_installer_script.py | compared the conftest-renamed module attribute | reads AGENT_MUTEX_NAME from the shipped source | stricter: checks what ships |
| test_single_instance.py::test_a_buffer_from_before_ended_reason_still_starts | fake TrayApp | real TrayApp + session stub; all assertions kept (judged legitimate by review F) | NEW-E1 moved the migration to the production path |
| test_end_session.py shutdown test | stop/session asserts | + final-flush row and hooks-removed asserts | review C gap |

---

## Test-change ledger — R1 package (G-2 + NEW-A5), 2026-10-08

Rule (handoff §20): a test changes only for a stricter or equivalent replacement, and the change is
logged here. **No assertion was deleted or relaxed in this package.** Suite 528 → **603 passed**.

### New test files

| File | Tests | Pins |
|---|---|---|
| `test_session_actions.py` | 23 | G-2. Drives pystray's REAL `_dispatcher` with the REAL popup-menu descriptors from `Icon._update_menu()` (`callbacks[i]` is what `_on_notify` invokes at `_win32.py:224`): every action reports its failures; no orphan `active` row; no input hook after a failed start; tooltip and menu header never disagree; End ends the row even when `stop()` raises; Resume refuses an already-ended session; wall-clock timestamps; Quit reports a failed closing step while WM_ENDSESSION never raises a box. |
| `test_consent_gate.py` | 38 | NEW-A5. The stored fact; each of D9's triggers; fail-closed on missing/blank/unverifiable; plain-language refusals; collection gated in the controller; the reinstall sequence; repeated reinstalls; re-consent restoring collection without touching the buffer; the marker file's own edge cases; and `main.run()` end to end, including that no collector exists before consent is established. |

### Added to existing files (additions only)

| File | Change | Why it is not a weakening |
|---|---|---|
| `test_collector.py` | +8 tests | `start()` atomicity and `quiesce()` (Finding 3, D10). New ground; nothing existing touched. |
| `test_installer_script.py` | +6 tests; `_strip_pascal_comments` now skips string literals; new `_resolved_script()` | The helper **stripped `{...}` blindly**, which also deleted Inno constants inside quoted strings (`ExpandConstant('{tmp}')`), so a test could read text with the interesting part removed. Fixing it makes the existing assertions test strictly more than before. |
| `test_single_instance.py` | +1 test (G-1, D13); `real_tray` gained `**kwargs` | The test closes review G's gap: a migration that also swallowed "database is locked" survived the old pair. The stub signature had to accept what `main.py` now passes it. |
| `test_onboarding_invariants.py` | +2 assertion blocks | Review → Confirm must record the consent fact, and a **failed** enrollment must leave none behind. Strictly stronger; no existing assertion changed. |
| `test_lifecycle_diagnostics.py` | expected startup sequence gained `install check install_id_known=True`, and the state line now also asserts `consent=missing` | The pinned sequence is longer and more specific than before — stricter. |
| `conftest.py` | new `mark_enrolled()` helper | See below. |

### The one systematic setup change

Nine tests set `client_state['enrollment']` to mean "a participant who finished setup". Since D8/D9
that is no longer sufficient — collection is gated on a stored consent fact as well. Those call
sites now use `conftest.mark_enrolled(store)`, which writes exactly what Review → Confirm writes.

Files: `test_duplicate_collection.py`, `test_single_instance.py` (×2), `test_no_platform_shell_out.py`,
`test_local_sessions.py` (×2), `test_lifecycle_diagnostics.py`, `test_finish_flow.py` (×2),
`test_end_session.py`.

This is a **setup** change, not an assertion change: every one of those tests still asserts exactly
what it asserted before, now about a participant who is genuinely able to collect. The tests that
deliberately represent an *enrolled but not consented* participant still write only `enrollment` —
that is the state under test in `test_consent_gate.py`, and it is the state every installation made
before 2026-10-08 is actually in.

In `test_finish_flow.py` the fake onboarding child now also records consent, because the real wizard
does; without that the agent would correctly stop at the consent gate and never reach the tray, so
the fake had become an inaccurate stand-in rather than the test being wrong.

### Mutation battery — 34/34 caught

Run from the session scratchpad; each mutant was proved to parse before being counted (rc 2 from a
collection error is not a catch — §26 item 11), and every file was restored and re-hashed to its
pre-mutation SHA-256.

Coverage: `collector.py` atomicity and teardown (5); the controller's reporting, rollback,
end-on-failure, resync, repaint, Resume guard, consent check and clock (10); `consent_gate`
evaluation and recording (6); `install_id` "cannot establish" semantics (2); `review.py` recording
(1); `main.py`'s startup gate (3); `tray.py`'s Quit reporting and menu wiring (2); `installer.iss`
marker value, uninstall deletion, file-name agreement and append mode (4); the G-1 migration (1).

Three mutants survived the first run and were **not** written off as equivalent:
- the controller's own teardown after a failed start (masked by `collector.start()` having become
  atomic) → added `test_the_action_layer_quiesces_a_session_that_does_not_clean_up_after_itself`,
  which uses a session that installs a hook and then raises without tidying up, so the action
  layer's guarantee is pinned independently of the collector's;
- the repaint after a **successful** action (the failure-path test passed by accident, because both
  surfaces happened to read "not collecting") → added
  `test_a_successful_start_repaints_the_icon_and_the_tooltip`;
- `record()` storing a sentinel such as `"unknown"` instead of `""` for an unestablishable
  installation → strengthened `test_a_consent_recorded_on_an_unverifiable_install_is_never_valid`
  to assert that whatever was stored cannot satisfy the gate even when the current installation
  reports that exact value.

### Addendum 2026-10-09 (correction round 1)

Suite 603 -> **609 passed**; mutants 34 -> **38/38 caught**. Two additions, both strictly stronger:
`test_a_controller_with_no_buffer_refuses_to_collect` (the fail-open default R1-G closed) and five
tests for the `--reconsent` child (R1-H). One **setup** change:
`test_the_action_layer_quiesces_a_session_that_does_not_clean_up_after_itself` now builds a real
buffer with a real consent fact, because it had been relying on the fail-open default to reach the
rollback path; none of its assertions changed. New mutants M35-M38 cover the fail-closed default
and the three guards in `run_reconsent_cli()`.

### Addendum 2026-10-09 (correction round 2, answering review H)

Suite 609 -> **617 passed**; mutants 38 -> **46/46 caught**. Eight tests added, all for defects an
independent verifier found: the Ruling A race (3), Tk-swallowed consent writes (3), concurrent
actions (1), and a running collector with lapsed consent (1). One test STRENGTHENED:
`test_resume_refuses_a_session_the_buffer_has_already_ended` now counts `session.start()` calls, so
it pins the pre-start guard rather than being satisfied by the new post-start re-validation --
without that, mutant M13 was masked by defence in depth instead of caught. No assertion was
relaxed or deleted. Two participant-facing failure messages were rewritten to stop asserting an
outcome the code may not have reached; no test asserted the old wording.

### Addendum 2026-10-09 (correction round 3, review H re-check)

Suite 617 -> **624 passed**; mutants 46 -> **54/54 caught**. Seven tests added, all for the F-1
residual and the unguarded Ruling A shutdown thread. One test STRENGTHENED:
`test_resume_is_refused_while_the_collector_is_ending_the_session` now also asserts the participant
is told the session finished and offered Start Session, which is what the specific
`SessionEndingError` branch exists for -- without that, mutant M53 (deleting the branch so it falls
to the generic handler) survived. Two of my own tests were corrected for faulty premises, not
relaxed: one asserted a message box that never appears because an existing guard refuses first, and
one clicked a menu item that was not on the stale menu. No assertion was deleted or relaxed.

### Addendum 2026-10-09 (correction round 4, review H round-3 re-check)

Suite 624 -> **626 passed**; mutants **59/59 caught** (plus one excluded as equivalent, named in the
fix log). Two tests added, both for things review H found: the stuck shutting-down flag (defect
N-1) and the unpinned explanation Start gives when the previous session is still finishing
(observation N-2, whose mutant had survived 228/228 in the verifier own battery). No assertion was
deleted or relaxed.

Two harness corrections worth recording, because both were passing mutants aimed at the wrong
code: M50 and M52 began silently mutating the new `_shut_down_inline` instead of the shutdown
thread, since the two functions share identical text and the harness replaces the first match. All
anchors are now generated from the source and asserted unique in the file, and the pair was split
into M50/M52 (thread) and M58/M59 (inline). A mutant that passes because it never touched the code
under test is indistinguishable from a test gap until it is checked.

### Addendum 2026-10-09 (NEW-B5, wall-clock epoch stamps)

Suite 626 -> **649 passed**; mutants 59 -> **68/68 caught**. New file
`agent/tests/test_wall_clock_epochs.py` (23 tests), written test-first: **22 failed, 1 passed**
against unmodified code, 23 pass after. The one that passed first time is the static
`test_nothing_deletes_epoch_rows_so_insertion_order_is_stable`, correctly green because nothing
deletes epoch rows -- it exists to keep that true, since `rowid` queue ordering depends on it.

ONE EXISTING TEST REPLACED, STRICTLY STRONGER:
`test_sqlite_store.py::test_unsent_rows_come_back_oldest_first` pinned `ORDER BY epoch_start_ms` by
inserting rows OUT of monotonic order (3000, 1000, 2000) -- a scenario the collector never
produces -- and sorting by that column, which is not chronological across a reboot because the
counter resets. The requirement (chronological order) is unchanged; the mechanism is now insertion
order. The replacement keeps the original ordinary case and ADDS the reboot case the old assertion
would have got wrong. Proved by mutation: reverting to `ORDER BY epoch_start_ms` fails both the
replacement and the new queue-order test, with the file restored byte-identically
(`93cd1baa10f88823` before and after). No assertion was deleted or relaxed.

Nine new mutants B1-B9 cover: wall end not sampled at the flush, an unobserved start inferred
instead of left NULL, the carried boundary never advanced, `start()` not resetting it (a pause being
absorbed), the pair never reaching the insert, ordering reverted to a clock, unplaceable rows
becoming upload candidates, the migration swallowing a locked/read-only buffer, and the migration
never running. Every anchor was generated from the real source and asserted unique in the file.

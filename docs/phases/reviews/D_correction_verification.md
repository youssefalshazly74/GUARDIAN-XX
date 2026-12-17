# D — Re-verification of the main agent's Phase D corrections (D-1 … D-8)

Auditor: same independent reviewer as A and C. Date: 2026-10-08.
Scope: only the corrections recorded in `.claude/phase2/FIX_VERIFICATION_LOG.md` § "Phase D".
Rules kept:
- Not run: GuardianX.exe, the installer, the uninstaller, the onboarding wizard.
- No real hooks (`nohook_plugin` only).
- Not touched: the real `~\.guardianx`, HKCU Run, and the real mutex names.
- Every Python run used `-B` / `PYTHONDONTWRITEBYTECODE` (never `-E`).
- Every repo mutation was restored byte-identically, with hash proof.
- No commits.

## 0. Baseline (PROVEN)

- **Hashes** all match the log: main eca3ba8ecdcb8b92, single_instance aae05569dabca5e8,
  tray fe4d7d03e28c53a3, sqlite_store 40a4c7160aff930e, conftest 522af7fa798e8372, the four
  test files, installer.iss 09caf72213ff (unchanged). The protected collector, phase1_profile
  and phase0 tool are unchanged.
- **Rebuild:** exe 7CFF9620…2EFE, installer 45FEC9FB…5629. Frozen exe vs corrected source:
  **47/47 modules SAME**.
- **Full suite** (instructed command): **518 passed, 0 xfailed**, 4 pre-existing warnings,
  inert `{'keyboard': 49, 'mouse': 32}`, 0 `__pycache__`.
- **End state:** main.py, tray.py, sqlite_store.py and installer.iss re-hashed after all
  mutations, all at baseline; 0 `__pycache__`.

## 1. Mutation battery (`scratchpad\phd\mutate_d.py`; FULL suite per mutant; each restored + hash-verified)

| ID | Mutant | Result | Failing test |
|---|---|---|---|
| MC-1 (Phase C survivor) | `__import__('platform').system()` in `main.run` | **CAUGHT** | test_the_whole_agent_startup_path… |
| MC-2b (Phase C survivor) | lock block moved verbatim below onboarding | **CAUGHT** | test_a_launch_during_onboarding_never_opens_a_second_wizard |
| MC-4 (Phase C survivor) | shutdown sets `_running=False` instead of `stop()`+flush | **CAUGHT** (2 tests) | test_shutdown_stops…, test_a_failing_collector_stop… |
| MC-5 (Phase C survivor) | `// RegDeleteValue(...)` | **CAUGHT** | test_uninstall_removes_the_run_value_explicitly |
| MC-5b (new) | `(* RegDeleteValue(...) *)` | **CAUGHT** | same |
| MC-5c (new) | `if False then RegDeleteValue(...)` (dead code) | SURVIVED | — (inherent limit of a static script check; the VM uninstall run is the real check) |
| MD-1b (new) | `os.system('ver >NUL')` on the startup path | **SURVIVED** | — |
| MD-6a (new) | stale cleanup executed by a SECOND launch (before it owns the lock) | **SURVIVED** | — |
| MD-6b (new) | stale UPDATE without `WHERE status='active'` | **SURVIVED** | — |
| MD-4a (new) | onboarding lock released right after it is taken | **SURVIVED** | — |
| MD-5a (new) | isolation removed around `end_local_session` | **CAUGHT** | test_one_failing_step_does_not_skip_the_others |

All four of my Phase-C survivors are now caught. The new survivors are assessed below.

## 2. Per correction

**D-1 (F1 test gap) — VERIFIED SOLVED.** MC-1 is caught by a test driving the real `main()`
(unknown argv included) to the tray loop. Residual (low): MD-1b survives. The fixture traps
`subprocess.Popen`/`check_output` and the stdlib-platform functions, but not
`os.system`/`os.startfile`/`os.spawn*`, so a child process started that way passes a test whose
name promises "no child process". Required: trap those too. Acceptance: MD-1b caught.

**D-2 (F2 test gap) — VERIFIED SOLVED.** MC-2b is caught by a dedicated test (the first agent
parks in its onboarding child, a second `main()` runs, exactly one wizard). The suite passes, and
the verbatim move used in Phase C now fails.

**D-3 (second-launch wording) — VERIFIED SOLVED.** The text is now true in both normal states of
the lock holder: the wizard still open ("please finish it there"), and running in the background
(^ / right-click). Edge (low, code reading): the lock is also held while the first agent shows
its own modal error (DPI failure, FATAL box) and before it exits. A second launch in that window
says it is running when it is about to stop.

**D-4 (hand-typed `--onboarding`) — VERIFIED SOLVED** for the finding (`main.py:133-160`):
- It refuses when enrolled; a second wizard sees `ONBOARDING_MUTEX_NAME` held and returns 0.
- If the lock cannot be created, it logs and falls back to the enrollment check.
- The lock handle lives in `_held` for the child's life and the kernel releases it when the child
  exits.
- The normal agent → child path is unchanged: the parent never takes the onboarding lock (suite
  green, D-2 test).
- Residuals (low):
  - MD-4a survives: no test runs two in-process wizards against the process's own lock.
  - SUPPORTED INFERENCE, not executed. If the parent agent is killed while its wizard is open and
    GuardianX is launched again, the new agent's child sees the orphan wizard's lock and exits.
    The new agent then logs "Onboarding closed without enrollment" and exits silently. If the
    participant then finishes in the orphan wizard, no agent is running until the next launch,
    although the Ready copy says GuardianX keeps running.

**D-5 (F3 defect a: silent handler failure) — VERIFIED SOLVED.**
- `_stop_and_exit` (`tray.py:161-183`) runs each step in `attempt()` and logs
  `while closing, <step> failed: …` to agent.log; MD-5a is caught.
- **Quit** uses the same function: behaviour is unchanged on success, and failures are now logged
  instead of being swallowed by pystray.
- **`_session_active = False` after a failed `end_local_session`:**
  - The in-memory flag is set while the DB row stays `active`.
  - That is not a hidden un-ended session: the failure is logged, the process is exiting
    (Quit/ENDSESSION), and D-6 closes the row at the next start.
  - The cost is that its `ended_reason` becomes "GuardianX stopped without ending the session
    (found at next start)" instead of the shutdown reason; the agent.log line keeps the cause.
  - This guarantee depends on D-6 actually running (see NEW-D1).

**D-6 (F3 defect b: stale active session) — REGRESSED (narrow case).** The target behaviour
works: an active row left by a dead agent is ended with an explicit reason, `ended_at_ms` is left
NULL, it runs after the lock, and no table is created on a fresh buffer. But the correction
introduced a startup failure, and its key invariants are unpinned:

- **NEW-D1 — agent cannot start on a buffer whose `local_sessions` predates `ended_reason`
  (PROVEN, before/after).**
  - **Setup** (`phd\legacy_schema.py`): an enrolled scratch buffer whose `local_sessions` lacks
    the `ended_reason` column, tested once with an active row and once with no rows; the real
    `main()` was run 3× with the lock released between runs.
  - **AFTER D-6:** `1, 1, 1`, the "GuardianX — unexpected error" box each time, and agent.log
    `FATAL … sqlite3.OperationalError: no such column: ended_reason`. It fails even with zero
    active rows, because the statement does not compile.
  - **BEFORE D-6** (call disabled by mutation, restored, hash eca3ba8ecdcb8b92 re-verified):
    `0, 0, 0`, no box.
  - **Root cause:** `end_stale_active_sessions` (`sqlite_store.py:325-336`) checks that the table
    exists but skips the column migration (`ALTER TABLE … ADD COLUMN ended_reason`) that
    `_ensure_local_sessions_table` performs. It now runs before `TrayApp.__init__`, whose
    `get_active_local_session` used to perform that migration on every start, so every launch
    dies before the migration can happen.
  - **Prevalence: UNKNOWN.** Only buffers created by a build whose schema lacked the column are
    affected. The store's own ALTER fallback shows such tables were anticipated. No historical
    copy was available to check, and I did not open the real `~\.guardianx`.
  - **Impact when present:** total (no start, every launch), although it fails safe (nothing
    collected, a visible error).
  - **Required change:** when the table exists, apply the guarded column migration first (without
    creating the table); or contain the failure (log it, skip the cleanup, continue).
  - **Acceptance:**
    - A test seeds a legacy table (with and without an active row): `main()` returns 0, the column
      exists, the active row is ended with the reason, and ended rows are untouched.
    - A fresh buffer still gets no table.
- **NEW-D2 — D-6 invariants unpinned (test gaps):**
  - **MD-6a survives.** Running the stale cleanup from a second launch, i.e. before owning the
    lock, passes the suite. In production that would mark the RUNNING agent's live session ended
    while its collector keeps writing epochs under it.
    - Required test: with agent A holding the lock and an active session, a second `main()` exits
      0 and A's row is still `active` with `ended_reason` NULL.
  - **MD-6b survives.** Dropping `WHERE status='active'` passes the suite, yet at every start it
    would rewrite the `ended_reason` of every previously ended session (provenance corruption).
    - Required test: a normally ended row keeps its reason and `ended_at_ms` across a start.
  - **Acceptance:** MD-6a and MD-6b caught.
- **Other checks:**
  - `phase1_profile.py` uses its own temp DB and `TrayApp.run_detached()`, never `main.run`, so
    D-6 cannot affect it. Its TrayApp now also gets the end-session handlers (harmless).
  - No other agent code reads `local_sessions` (grep).
  - Within `main.run`, no session is started before the cleanup; the onboarding and Settings
    children never touch `local_sessions`.
  - Forward note (non-gating): rows with `status='ended'` and `ended_at_ms` NULL must be accepted
    by Phase 3 sync/analysis.

**D-7 (F3 test gap) — VERIFIED SOLVED.**
- MC-4 is caught. The test asserts epochs+rejected +1 and that both listeners are gone.
- Timing robustness: `test_end_session.py` (7 tests) ran **15/15 green** with 6 CPU-burner
  processes on 8 cores.

**D-8 (F4 test gap) — VERIFIED SOLVED.** MC-5 (`//`) and MC-5b (`(* *)`) are caught. MC-5c
(dead code) survives, which is the expected limit of a static check; the VM uninstall run remains
the real verification.

## 3. Updated fix verdicts

| Fix | Verdict | Basis / what remains |
|---|---|---|
| F1 | **VERIFIED SOLVED** (host) | mechanism + whole-startup test; VM 4688 re-run = confirmation; MD-1b test hardening (low) |
| F2 | **VERIFIED SOLVED** (host, real kernel objects) | MC-2b now caught; VM multi-launch = confirmation |
| F3 | **PARTIALLY SOLVED** | (a) and (c) closed; (b) closed but regressed (NEW-D1) and unpinned (NEW-D2); real sign-out/shutdown with real hooks = VM only |
| F4 | **UNPROVEN** | script-level correct and tests hardened; install/uninstall/upgrade behaviour = VM only |
| F5 | **PARTIALLY SOLVED** (interim by design) | D5 deferred; notification display = VM only |

## 4. NEW issues (summary)

| ID | Severity | Status |
|---|---|---|
| NEW-D1 | MATERIAL when present (startup impossible; prevalence unknown) | PROVEN before/after; must fix before F3 can close |
| NEW-D2 | test gap (invariants of D-6) | PROVEN by surviving mutants MD-6a, MD-6b |
| NEW-D3 | low | MD-1b (`os.system` not trapped), MD-4a (own-process wizard lock) survive |
| NEW-D4 | low, dev-only | `notify.log` `print()` to a cp1252 console raises `UnicodeEncodeError` inside `main()`'s FATAL handler when the repo path is non-ASCII (observed in my probe). The error reporter crashes when run from a terminal. Frozen/pythonw unaffected (stdout None). |
| NEW-D5 | low, SUPPORTED INFERENCE | orphan-wizard sequence after the parent agent is killed (D-4 residual) |

## 5. VM-only (unchanged list)

- **F4 (a):** fresh install, Run value absent.
- **F4 (b):** reinstall over an existing command, value unchanged.
- **F4 (c):** uninstall/Setup with the agent running: AppMutex prompt, no 0x5.
- **F4 (d):** after uninstall, no process, folder or Run value remains.
- **F3:** real sign-out and `shutdown /r` with real hooks; session ended with the Windows reason;
  last epoch flushed; no "app is preventing shutdown".
- **F5:** notification at Finish only.
- **F1/F2:** Explorer launches, 0 `cmd` children, exactly one agent.

Use the 7CFF9620 / 45FEC9FB build, with old-build agents killed first.

# E — Localized re-verification of the Phase E corrections (E-1 … E-4)

Auditor: same independent reviewer as A, C, D. Date: 2026-10-08.
Scope: only `.claude/phase2/FIX_VERIFICATION_LOG.md` § "Phase E" (my Phase D findings NEW-D1,
NEW-D2 and the minor gaps). The earlier reviews were not redone.
Rules kept:
- Not run: GuardianX.exe, the installer, the onboarding wizard.
- No real hooks (`nohook_plugin`).
- Not touched: the real `~\.guardianx`, HKCU Run, and the real mutex names.
- All Python ran with `-B` / `PYTHONDONTWRITEBYTECODE` (never `-E`).
- Every mutation was restored byte-identically and hash-checked.
- No commits.

## 0. Baseline (PROVEN)

- **Hashes** match the log: sqlite_store 0a125fb32df67a21, main d1fb0b8fa3c9fd63,
  test_single_instance 56ae7842545f2c04, test_no_platform_shell_out 0130895b4fddcdc2; tray,
  single_instance and conftest unchanged since Phase D.
- **Rebuild:** exe 943ECCD2…AF70, installer E20FE717…2D9C. Frozen exe vs source: **47/47 SAME**.
- **Full suite:** **524 passed, 0 xfailed**, 4 pre-existing warnings, inert hooks, 0 `__pycache__`.
- **End state:** sqlite_store 0a125fb32df67a21 and main d1fb0b8fa3c9fd63 re-verified after
  every mutation; 0 `__pycache__`.

## 1. Stress tests on real SQLite (`scratchpad\phe\legacy_e.py`, `legacy_e2.py`, `holder.py`)

Each case uses a scratch enrolled buffer containing one ended row (`OLD-ENDED`, 2.0, reason NULL)
and, unless noted, one active row (`OLD-ACTIVE`). The real `main()` is started twice, releasing
the lock between starts. "Current schema" means the table already has the `ended_reason` column.

| Case | Start 1 | Start 2 | Rows / column |
|---|---|---|---|
| **legacy table, my Phase D repro** | **0** | 0 | column added; OLD-ENDED untouched (ended, 2.0, NULL); OLD-ACTIVE ended, `ended_at_ms` NULL, stale reason |
| current schema | 0 | 0 | same |
| legacy + concurrent WAL **reader** holding an open read transaction (20 s) | 0 (no wait) | 0 | same |
| legacy + external **write** transaction held 5 s | 0 (waited 5.0 s) | 0 | same |
| legacy + DB files **read-only** | 1, FATAL logged as **"no such column: ended_reason"** | 0 (after unlock) | — |
| current schema + read-only | 1, FATAL "attempt to write a readonly database" | 0 | — |
| legacy + external write lock held **45 s** | 1 after 33 s, FATAL logged as **"no such column: ended_reason"** | 0 | — |
| current schema, **no active row**, external write lock 45 s | **1 after 33 s, FATAL "database is locked"** | 0 | — |
| same as the previous row with the **pre-D-6** behaviour (cleanup disabled by mutation, REAL `TrayApp` constructor; restored, hash d1fb0b8fa3c9fd63 re-verified) | **0 (0.0 s)** | 0 | — |

## 2. Mutation battery (`scratchpad\phe\mutate_e.py`; FULL suite per mutant; syntax-checked; restored + hash-verified)

| Mutant | Result |
|---|---|
| MD-E1a migration call removed from `end_stale_active_sessions` | **CAUGHT** (legacy test ×2) |
| MD-E1b migration moved after the UPDATE | **CAUGHT** (legacy test ×2) |
| MD-E1c migration before the existence check (creates the table on a fresh buffer) | **CAUGHT** (fresh-buffer test) |
| MD-6a cleanup run by a second launch | **CAUGHT** (test_a_second_launch_never_closes_the_live_agents_session) |
| MD-6c cleanup before taking the lock, on every launch | **CAUGHT** (3 tests) |
| MD-6b `WHERE status='active'` dropped | **CAUGHT** (3 tests) |
| MD-1b `os.system('ver')` on the startup path | **CAUGHT** |
| MD-1c `os.spawnv(P_WAIT, python, -c pass)` on the startup path | SURVIVED |
| MD-4a wizard lock released right after it is taken | **CAUGHT** (lifetime test) |
| MD-E4a "setup window is already open" box also shown on the NORMAL wizard path | SURVIVED |

## 3. Verdicts

**E-1 (NEW-D1) — VERIFIED SOLVED.**
- My own Phase D legacy repro now starts (0, 0) with the column migrated.
- Already-ended rows are untouched; the stale active row is ended with `ended_at_ms` NULL.
- A fresh buffer still gets no table.
- A concurrent WAL reader and a short external write lock are handled.
- The three ordering mutants (E1a/b/c) are caught.

**E-2 (NEW-D2) — VERIFIED SOLVED.** All three dangerous orderings I could devise are caught: the
second launch cleaning up, cleanup before the lock on every launch, and the WHERE clause dropped.

**E-3 — VERIFIED SOLVED** for the finding (`os.system`, `os.popen` now trapped; MD-1b caught).
Residual, low: `os.spawn*` / `os.startfile` / `os.exec*` are not trapped (MD-1c survives).

**E-4 — VERIFIED SOLVED** (`scratchpad\phe\e4_probe.py`):
- Normal child path: wizard shown, **no box**.
- Another wizard *process* alive (separate holder process, as after a killed parent): wizard not
  shown, exactly one box, "The GuardianX setup window is already open." (true).
- After that process dies: wizard shown, no box.
- The lifetime mutant is caught.
- Residual, low: nothing asserts the box is *absent* on the normal path (MD-E4a survives).

**F3 (updated) — PARTIALLY SOLVED.**
- Host-verifiable: (a) silent handler failure, (b) stale session (now including legacy buffers)
  and (c) flush assertion are all solved and pinned.
- What keeps F3 from VERIFIED SOLVED:
  - The real sign-out and `shutdown /r` with real hooks is VM-only.
  - The low-severity NEW-E1 below.

## 4. NEW issues

**NEW-E1 — external write lock longer than 30 s at agent start now aborts startup (low; PROVEN,
before/after; origin D-6, not caught in Phase D).**
- **Evidence:** in the current-schema, no-active-row case, `main()` fails after 33 s with
  "database is locked" and the "unexpected error" box. The pre-D-6 code with the real
  `TrayApp` constructor started in 0.0 s under the same lock. The next start succeeds, so the
  failure is transient.
- **Root cause:** `end_stale_active_sessions` always runs an `UPDATE`. Even when no row matches,
  that write needs the database write lock, so it waits the 30 s busy timeout and raises into
  `main()`.
- **Likelihood:** low, because with the single-instance lock only a foreign tool, or an orphaned
  Settings process in a long write, could hold such a lock.
- **Required change:** read first (`SELECT 1 … WHERE status='active' LIMIT 1`) and UPDATE only when
  something is stale; optionally log and continue on a lock failure. Do not leave TrayApp to adopt
  a row that could not be closed.
- **Acceptance:** with an external `BEGIN IMMEDIATE` held for 45 s and no active row, `main()`
  returns 0 promptly. With an active row, behaviour is unchanged.

**NEW-E2 — the real cause is masked on legacy buffers (diagnostic quality, low; PROVEN).**
- **Evidence:** on a legacy buffer that is read-only or write-locked longer than 30 s, the FATAL
  line says **"no such column: ended_reason"**, not the real "attempt to write a readonly
  database" / "database is locked".
- **Root cause:** `_ensure_local_sessions_table`'s `except sqlite3.OperationalError: pass` swallows
  every ALTER failure, not just "duplicate column name". This code is pre-existing and also ran in
  `TrayApp.__init__` before Phase D, but it is now on a path whose next statement fails fatally.
- **Required change:** ignore only "duplicate column name"; re-raise (or log) anything else.
- **Acceptance:** in the legacy read-only and legacy locked cases, agent.log names the real cause.

**Test residuals (low):** MD-1c and MD-E4a survive (see §2).

## 5. Bottom line

The Phase E chain is **clean of material issues**: NEW-D1 and NEW-D2 are fixed and pinned, and
E-3 and E-4 do what they claim. Two low-severity items remain open:
- NEW-E1: a transient startup abort under a foreign write lock longer than 30 s.
- NEW-E2: a misleading error text on legacy buffers.

Plus two low test gaps (MD-1c, MD-E4a).

VM-only, unchanged:
- **F3:** real sign-out and shutdown with real hooks.
- **F4:** install, upgrade and uninstall.
- **F5:** the notification at Finish.
- **F1/F2:** confirmation with Explorer launches.

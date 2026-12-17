# F — Localized re-verification of the Phase F corrections (NEW-E1, NEW-E2, gaps, ledger change)

Auditor: same independent reviewer as A, C, D, E. Date: 2026-10-08. Scope: `.claude/phase2/FIX_VERIFICATION_LOG.md`
§ "Phase F" only. Same hard rules as before.
- Never run: GuardianX.exe, the installer, the uninstaller, the onboarding wizard.
- Hooks: `nohook_plugin` only.
- Never touched: the real `~\.guardianx`, HKCU Run, the real mutex names.
- Python: `-B`, never `-E`.
- Repo mutations: each restored and hash-verified.
- No commits.

## 0. Baseline (PROVEN)
- **Hashes** match the log.

  | File | SHA-256 prefix |
  |---|---|
  | `sqlite_store.py` | caee372fcae09d80 |
  | `test_single_instance.py` | 13b14618b2ef9b46 |
  | `test_no_platform_shell_out.py` | dc6d43a96ae6ddb3 |
  | `main.py` | d1fb0b8fa3c9fd63 |
  | `tray.py` | fe4d7d03e28c53a3 |
  | `installer.iss` | 09caf72213ff |

- **Rebuild:** exe 04B03DFA…FD99, which matches the source 47/47 modules. Installer 7C8840A3…4F98.
- **Suite:** 528 passed, 0 xfailed, inert hooks, 0 `__pycache__`.

## 1. Stress matrix — real `main()` with the REAL `TrayApp` constructor (`scratchpad\phf\legacy_e2.py`, `holder.py`)

| Buffer | Condition | Start 1 | Start 2 |
|---|---|---|---|
| legacy | active row | 0 (0.0 s); column added; old ended row untouched; stale row ended, NULL time | 0 |
| legacy | no active row | 0 (0.0 s); column added by the TrayApp constructor | 0 |
| legacy | concurrent WAL reader | 0 (0.0 s) | 0 |
| legacy | external write lock 5 s | 0 (5.1 s) | 0 |
| **current** | **no active row + external write lock 45 s** | **0 (0.0 s)** (NEW-E1 fixed; Phase E: 1 after 33 s) | 0 |
| current | **stale row + external write lock 45 s** | 1 after 33 s, FATAL **"database is locked"** (true cause) | 0 |
| legacy | stale row + lock 45 s | 1 after 33 s, **"database is locked"** (was "no such column") | 0 |
| legacy | no active row + lock 45 s | 1 after 33 s, **"database is locked"** (raised by the TrayApp-constructor migration) | 0 |
| current | read-only, no active row | **0** (tolerated, as before) | 0 |
| current / legacy | read-only + stale row | 1, FATAL **"attempt to write a readonly database"** | 0 after unlock |
| legacy | read-only, no active row | 1, **"attempt to write a readonly database"** (was "no such column") | 0 after unlock |

## 2. The coordinator's specific questions
- **Does NEW-E2's re-raise in the TrayApp constructor crash a start that used to be tolerated?**
  - **Never on an already-migrated buffer** (PROVEN). There the ALTER fails at prepare time with
    "duplicate column name" (still ignored) and takes no lock: a current-schema buffer starts with
    a 45 s external write lock (0.0 s), and read-only with nothing stale also starts.
  - **Only on a legacy buffer that cannot be written** (read-only, or locked for more than 30 s).
    The start now aborts visibly with the true cause, instead of starting and failing later
    (pre-D) or failing with a misleading "no such column" (Phase E).
  - On a read-only buffer the agent cannot record anything, so a visible refusal is the right
    behaviour. The lock case is transient: the next start succeeds.
  - **NOT A DEFECT.**
- **NEW-E1 with a stale row AND an external lock:** the start aborts after the 30 s busy timeout
  with the true cause, and the next start closes the row.
  - This is the only safe choice short of adopting a session that could not be closed (the
    adoption bug D-6 removed).
  - Likelihood is low: with the single-instance lock, only a foreign tool can hold such a lock.
  - **NOT A DEFECT; accepted, visible, transient.**
- **Ledger change to `test_a_buffer_from_before_ended_reason_still_starts`: legitimate, not a
  weakening.**
  - Every assertion is kept (`main()==0`, collector and tray built, column present, ended row
    untouched, stale row ended with NULL time and the reason).
  - The test now exercises the real production migrator (the TrayApp constructor), where before it
    used a fake.
  - Removing the TrayApp-path migration is reported CAUGHT; MF-2 also hits this test.

## 3. Mutation battery (`scratchpad\phf\mutate_f.py`; full suite each; syntax-checked; restored + hash-verified)

| Mutant | Result |
|---|---|
| MF-1 read-first removed | **CAUGHT** (held-lock test) |
| MF-2 read-first inverted | **CAUGHT** (3 tests) |
| MF-3 migration also swallows "locked" errors | SURVIVED (low: only the read-only cause is pinned) |
| MF-4 blanket `pass` restored | **CAUGHT** (real-cause test) |
| MF-5 read-first looks for status 'ended' | **CAUGHT** (2 tests) |
| MF-6 "setup window already open" notice on the normal wizard path | **CAUGHT** (normal-path test) |

The whole-startup trap covers every `os.spawn*`/`exec*`/`startfile`, so the Phase E survivor
MD-1c (`os.spawnv`) is now covered by the fixture. I did not mutate `os.startfile` on the host,
because the call would launch something real.

## 4. Verdicts
| Item | Verdict |
|---|---|
| NEW-E1 | **VERIFIED SOLVED** (0.0 s start under a 45 s lock with nothing stale; MF-1, MF-2, MF-5 caught) |
| NEW-E2 | **VERIFIED SOLVED** (true causes surface; duplicate-column still silent; MF-4 caught; MF-3 low gap) |
| spawn/exec/startfile gap | **VERIFIED SOLVED** (fixture covers them) |
| normal-wizard-path notice gap | **VERIFIED SOLVED** (MF-6 caught) |
| ledger change | legitimate |

**Part 1 is clean of MATERIAL issues.** The only residual is low: MF-3 survives.

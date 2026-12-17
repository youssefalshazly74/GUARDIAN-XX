# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this project is

GuardianX **Stage 1** — a Windows desktop agent plus (from Phase 3) a FastAPI/Postgres server that
collects behavioural telemetry from consenting participants. Stage 1 **only collects**. It never
scores, classifies or detects anything: training and freezing the anomaly-detection model is
Stage 2, a separate effort and not this repository.

The one fact that drives every engineering decision here: the model trains on this dataset
**exactly once and is then sealed**. There is no patch release for a frozen network trained on
quietly wrong data. That is why this codebase records measurement failure rather than papering
over it, and why "the code looks right" is never accepted in place of a measured number.

## The documents are the contract — read them before writing code

Read in this order, every session, before touching anything:

1. `PHASE_LOG.md` — **the Current State banner at the top**. The only truthful record of what is
   actually done and what runs next. Do not trust an entry below the banner without checking the
   repository state it claims (open the file it names, re-run the test it names).
2. `PROJECT_CONTEXT.md` — in full.
3. `AGENT_BRIEFING.md` — in full; §4 and §8 matter most.
4. `IMPLEMENTATION_DIRECTIVE.md` — §0 (how you operate + the banned-shortcuts table), §0.5 (phase
   discipline), §0.6 (the review cycle), then the section for the phase you are on.

**`build_spec.html` is the literal contract.** Section numbers (§01–§09) are referenced throughout
the code and this file. If anything disagrees with it, it wins. `implementation_plan.html` is the
reasoning behind decisions (reference). `telemetry_pipeline_spec.html` is history, superseded
wherever it conflicts.

Where the code cites a section — and it does, constantly — that citation is load-bearing. Changing
the behaviour means changing the spec section in the same edit, with a dated note, the way §01,
§04, §05 and §07 already carry them.

## Phase discipline

Work proceeds in numbered phases 0–9. A phase is **not** done when the code is written and the unit
suite is green. It is done when:

1. the phase's **gate** actually ran and produced a real measured number;
2. a genuinely independent subagent re-derived correctness and re-ran that gate;
3. the reviewer wrote findings into `REVIEW_LOG.md` tagged `[OPEN]`;
4. every `[OPEN]` became `[FIXED]`, `[ANSWERED]`, or was escalated to the user;
5. at zero `[OPEN]`, the phase is logged in `PHASE_LOG.md` and the Current State banner updated.

Never delete an `[OPEN]` line — re-tag it, keep the history. Update the banner before ending a
session; it must be true without reading anything below it.

**Current status changes, so check the banner rather than trusting this paragraph:** as of
2026-09-16, **Phase 0 and Phase 1 are both closed** and **Phase 2 is IN PROGRESS — not closed.**
Phase 0's ±5% sensor gate passed 39/39 on 2026-09-14, and its independent §0.6 review concluded it
may close. Phase 1's live overhead gate passed on 2026-09-14 (CPU mean 0.31%, RAM mean 29.36MB; 3 of
10 epochs flagged, 0 quarantined, 0 dropped), and its final independent §0.6 review concluded MAY
CLOSE with zero `[OPEN]` on 2026-09-15. A phase whose gate passed is not a phase that closed; see
§0.6.

Phase 2 (onboarding UI, installer, keyboard-hook re-registration) has its code and automated tests
in place, but **none of the three things that close it exist yet:** no clean-VM install has been
performed (Inno Setup is not installed and no installer has ever been compiled), no 10-minute live
overhead profile has been re-run since `collector.py` changed, and no independent §0.6 review of
Phase 2 has been requested — `REVIEW_LOG.md` has no Phase 2 entry. Display scaling is recorded as
NOT VERIFIED. Do not describe Phase 2 as complete.

## Commands

Windows. PowerShell or Git Bash both work; there is no pytest config file, so run from the
repository root so `agent.src.*` imports resolve.

```bash
python -m pytest agent/tests -q                     # full suite (457 tests, measured 2026-09-16)
                                                    # WARNING: plain pytest installs REAL OS keyboard
                                                    # and mouse hooks. Run it with the no-hook stub
                                                    # plugin (PHASE2_SESSION_PROMPT.md Appendix C).

python agent/src/main.py --onboarding               # the 10-screen onboarding wizard on its own
python agent/src/main.py --settings                 # the settings dialog on its own
python -m pytest agent/tests/test_epoch.py -q       # one file
python -m pytest agent/tests/test_epoch.py::test_name -q
python -m pytest agent/tests -q -k heatmap          # by keyword

pip install -r requirements.txt                     # pynput, psutil, PyYAML, pystray, Pillow, pytest

# Phase 0 gate — needs a human at the keyboard with a stopwatch, ~11 min.
# 8 routines since 2026-09-07 (R5, Ctrl held across shortcuts; §09 dated note).
# Writes ~/.guardianx/phase0_gate_results.txt
python agent/tools/phase0_sensor_validation.py
python agent/tools/phase0_sensor_validation.py --only R3   # redo named routines; writes
                                                           # phase0_partial_results.txt and can
                                                           # never print "Gate PASSED"

# Phase 1 gate — --live needs real hooks AND an operator. --synthetic needs no operator,
# but it is NOT hook-free: start() installs the real pynput hooks before the mode branch,
# so a synthetic run captures the machine's real input too. Don't run it while working.
# Neither mode can settle the gate under GATE_MIN_MINUTES (10).
python agent/tools/phase1_profile.py --live --minutes 10
python agent/tools/phase1_profile.py --synthetic --minutes 0.5

python agent/src/main.py                            # run the agent with a console
docker compose up -d postgres                       # Postgres only; no api service until Phase 3
```

`GuardianX.vbs` launches the agent under `pythonw.exe` with no console. The three `.bat` launchers
exist only so the gate tools can be handed to a tester without a terminal — **they must be deleted
or superseded once Phase 2's installer exists.**

## Architecture

One-way pipeline, from OS hook to a row on disk:

```
pynput hooks (keyboard/mouse) ──┐
                                ├─► hooks/event_queue.py ──► features/epoch.py ──┐
sampler thread (app_focus,    ──┘   (bounded, seq-numbered)   (drain + aggregate) │
 ram_sample; SAMPLE_INTERVAL_S)                                                   ▼
                                                       features/integrity.py (§07, 3 checks)
                                                       features/bounds.py    (vs feature_spec)
                                                                 │
                                                                 ▼
                                                       buffer/sqlite_store.py (sent = 0)
```

`collector.py` owns the lifecycle and the three threads. `main.py` is the entry point;
`ui/tray.py` is the only UI at Phase 1.

Cross-file behaviours you cannot infer from any single file:

- **`shared/feature_spec.yaml` is the single source of truth for the 12 features' units and
  bounds** (a transcription of §06). `config.py` loads it and `features/bounds.py` reads from it —
  nothing hardcodes a bound, so the agent and (from Phase 3) the server cannot drift on what
  "WPM must be 0–220" means. Change a bound there, not in code.
- **The hook callback timestamps, sequence-numbers and enqueues — nothing else.** Windows unhooks a
  slow low-level hook with no error anywhere, so all classification and arithmetic happens off that
  thread.
- **The queue is bounded and drops rather than blocks**, and the sequence number is allocated
  *before* the put is attempted. A dropped event therefore still consumes its number and leaves a
  visible hole. That ordering is what makes loss detectable at all — do not "fix" it.
- **`sensor_integrity_flag` is the project's central idea in code form.** Three §07 checks run
  before every epoch write: sequence gaps, click reconciliation (`2×doubles + singles == raw`), and
  keystroke reconciliation. Any failure flags the row. Nothing here silently corrects a value —
  recording the fact *is* the feature.
- **Out-of-bounds values are quarantined, never clamped and never dropped.** They go to a separate
  rejected table with the reason and the offending value intact. Clamping is explicitly banned by
  the Directive's shortcuts table; a clamped row is indistinguishable from a real one in training.
- **The SQLite buffer mirrors §02's nullability and CHECK constraints deliberately**, so a row the
  server would reject cannot be stored locally and ship later. `ram_pct` and `keyboard_latency_ms`
  are nullable; everything else is not. A false `0.0` latency would drag the session average toward
  zero — `NULL` is excluded from SQL `AVG()`, a false zero is not.
- **DPI awareness must be enabled before anything reads a screen dimension** (`platform/dpi.py`,
  called from `main.py`). Windows caches a process's awareness at first use; doing it later leaves
  the process with scaled coordinates while the mouse hook reports physical ones, collapsing most
  of the screen into one heatmap cell with no error raised.
- **Tests derive expected values by hand from the spec**, never by running the function and
  recording what it said. Keep it that way; a test written from output cannot catch a wrong formula.

## Data rules that hold everywhere

- Never transmit raw keystroke content or exact pixel coordinates off the device. Heatmap is a
  relative 10×10 grid cell; RAM is a percentage of system RAM, never raw MB.
- No row is written to `sessions` or `raw_epochs` before consent is checked and Start Session is
  pressed. Pause stops the hooks outright rather than discarding their output.
- Passwords and the 3 security answers: Argon2id, normalised (trim, casefold), constant-time
  compare, **never logged anywhere, including on failure**. One generic rejection message that
  never reveals which answer was wrong.
- First name / age / work field / email live only in the isolated encrypted `consent_records`,
  never joined into feature tables or training exports. The single exception is
  `GET /admin/api/participants/{id}/identity`, which must write a `view_pii` audit row.
- Network identity is a one-way hash of the default-gateway MAC — never a raw SSID or MAC.
  Location/GeoIP was removed from the design; do not reintroduce it.
- `.env` holds a live `SESSION_SECRET` and `PII_ENCRYPTION_KEY`. Never commit, share or package it;
  the tester zip is built from an explicit allow-list and asserts `.env` is absent afterwards.

## Environment traps, all previously hit here

- **The repository path is non-ASCII** (`C:\أشيائي\...`). Windows `.lnk` shortcuts marshal their
  string properties as **ANSI**, so a shortcut created here stores `C:\??????\...` and is dead on
  arrival — verified by write-then-read-back. The launchers resolve their own folder at runtime
  instead. This is an unsolved Phase 2 packaging risk; check anything that shells out through this
  directory, PyInstaller included.
- **Under `pythonw.exe` there is no console**: `sys.stdout`/`sys.stderr` are `None` and `print()`
  silently discards, so every failure looks like "nothing happened". Fatal paths report through
  `ui/notify.py` (a real message box) and write `~/.guardianx/agent.log`.
- **Execute failure paths, don't read them.** Every real defect in this repository was found by
  running the broken branch. Two launcher bugs shipped to a tester because they were only read.

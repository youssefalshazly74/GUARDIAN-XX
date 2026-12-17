# VM acceptance run — V11–V15 (R1: G-2 + NEW-A5)

> ## ⚠ DO NOT HAND THIS TO AN OPERATOR YET — CORRECTIONS PENDING
>
> A parallel read-only audit (`.claude/phase2/VM_READINESS_AUDIT.md`, 2026-10-09) found defects in
> this document. Several were confirmed against the source afterwards. Until it is reconciled
> against an actual post-NEW-B5 build, running it as written would produce false FAILs and at
> least one unobtainable piece of evidence. The audit holds the full list and the proposed
> corrections; the ones verified so far:
>
> | # | Defect in this document | Verified |
> |---|---|---|
> | 1 | **V11 expects `state … consent=valid` in the log. No such line is ever written.** `main.run()` logs the `state` line immediately after `open_store` (`main.py:331-332`), *before* the onboarding gate at line 347, so a fresh install logs `consent=missing`; and the later `consent_status` is logged only when it is NOT valid (`main.py:376-378`). A correct run would be scored FAIL. | **CONFIRMED from source** |
> | 2 | **V12 asks for a tray screenshot that cannot exist** — no tray is built until consent is valid, so the real observable is the absence of a shield. There is also no step for *declining* the agreement. | plausible; follows from the gate order |
> | 3 | **V13's "byte-identical `~/.guardianx`" will falsely fail** — the hashes are taken while the agent is running, and Quit writes `agent.log` and the WAL files. Hashes must be taken after Quit, before uninstall. | **CONFIRMED** (Quit writes "agent exited normally") |
> | 4 | V14's precondition is wrong: after V12/V13 a reinstall shows the *agreement*, not the wizard. | follows from the gate order |
> | 5 | **V15's "either outcome is a pass" conflates two mechanisms.** A startup failure is caught by `main()`'s FATAL wrapper, not by G-2's action layer, so it proves something different. Needs explicit PASS / INCONCLUSIVE / FAIL definitions. | **CONFIRMED from source** |
> | 6 | **The SQL dump instructions cannot run** — a PyInstaller onedir bundle ships no `python.exe`, and the buffer is in WAL mode, so all three database files must be copied out and queried on the host. | **CONFIRMED** |
> | 7 | §7's claim that V3–V7 "overlap heavily" with V11–V15 is overstated; only V1 overlaps cleanly. | accepted |
> | 8 | Chain of custody is incomplete: the installer is never hashed inside the guest, three stale installers share the file name, and §0.1 hashes only ten files. | accepted |
>
> §0's rule still stands and is now firmer: **the build must be made after NEW-B5 landed**, so every
> hash in §0.1 below is already obsolete. Reconcile this document against that build before use.


Written 2026-10-09. For the **user** to perform; Claude performs no installer action and claims no
result without the evidence named here. Nothing below has been run.

Supersedes nothing: V1–V10 (review G, the F1–F5 era) remain outstanding and are listed in §7 so one
VM session can cover both sets.

---

## 0. The build must be made first — the `dist/` artifacts are STALE

`dist/` holds the **pre-R1** build and must not be used:

| Stale artifact | SHA-256 (first 18) | Why unusable |
|---|---|---|
| `dist\GuardianX_Setup_v0.2.0.exe` | `7c8840a3e81bcbd527` | predates every R1 change: no consent gate, no install marker, no action layer |
| `dist\GuardianX\GuardianX.exe` | `04b03dfa7ec07c1bb6` | same |

The version string `0.2.0` is reused by every build, so **identify builds only by SHA-256**, never
by the file name or the installer's version field.

### 0.1 Source the build must come from

| File | SHA-256 (first 14) |
|---|---|
| `agent/src/collector.py` | `1534925f95377c` |
| `agent/src/session_controller.py` | `aa8c95431a6ae9` |
| `agent/src/consent_gate.py` | `65c8b33577f0db` |
| `agent/src/platform/install_id.py` | `50939742c3e745` |
| `agent/src/main.py` | `1fbf0024ad780a` |
| `agent/src/ui/tray.py` | `7aad731ed2675f` |
| `agent/src/ui/onboarding/review.py` | `0f514b8586d56f` |
| `agent/src/ui/onboarding/reconsent.py` | `47f577d656b745` |
| `agent/src/buffer/sqlite_store.py` | `e4f764d48a971c` |
| `agent/installer/installer.iss` | `db610124153172` |

Confirm these before building. If any differs, the tree has moved on and this checklist's
expectations must be re-derived.

### 0.2 Build steps (PyInstaller 6.22.3 onedir, then Inno Setup 6.7.3)

Per handoff §24 and Ruling D — venv **outside** the repository:

```
set PYTHONDONTWRITEBYTECODE=1
python -m PyInstaller --noconfirm --clean --distpath dist --workpath <dir outside the repo> agent\installer\guardianx.spec
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" agent\installer\installer.iss
```

Then assert, before touching the VM:
1. `dist\GuardianX\GuardianX.exe` exists, and its SHA-256 **differs** from `04b03dfa…`.
2. `dist\GuardianX_Setup_v0.2.0.exe` exists, and its SHA-256 **differs** from `7c8840a3…`.
3. No `.env`, `.env.example` or `__pycache__` anywhere in `dist\GuardianX\`.
4. `dist\GuardianX\_internal\shared\feature_spec.yaml` is hash-identical to
   `shared\feature_spec.yaml` (`ea3af68f190e…`).
5. `dist\GuardianX\_internal\agent\installer\icon.ico` present.
6. **Record both new SHA-256 values.** They are the identity of everything below.

> The marker file `install_id.txt` must **not** be present in `dist\GuardianX\` — Setup writes it
> at install time. If it is in the build, the mechanism is broken before the VM sees it.

### 0.3 VM preconditions and safety

- VM: VMware `GuardianX-Win11-Clean`. It is encrypted, so snapshot operations are yours.
- **Revert to a clean snapshot.** The VM may still hold agents and GuardianX state from the
  2026-10-08 runs; the snapshot named "GuardianX-Clean-Baseline" was **not** clean in run 1.
  Before starting, confirm absent: `%LOCALAPPDATA%\Programs\GuardianX`, `%USERPROFILE%\.guardianx`,
  `HKCU\…\Run\GuardianX`, any `GuardianX.exe` process, Start Menu and desktop shortcuts.
- **Kill every old-build GuardianX.exe first.** Pre-R1 agents hold no mutex, so Setup cannot see
  them and will happily install over a running one, producing false results.
- Enable process-creation auditing (4688 **with command line**) and 4689.
- **Fictional participant data only.** Never a real name or a real email: evidence screenshot
  `141207.png` from a previous run captured what looks like a real address, and that is still an
  open privacy item (NEW-A8).
- Never point any test at the host's real `~/.guardianx`; it holds the accepted Phase 0/1 gate
  artifacts.

### 0.4 Evidence to capture for every test

For each test: the exact action taken, a screenshot of anything on screen, the relevant
`%USERPROFILE%\.guardianx\agent.log` lines, and the command output named in the test. At the end,
copy `agent.log` and the `local_sessions` / `client_state` dumps out of the VM and record SHA-256
for each file. A test with no evidence is **not** a pass.

Useful read-only commands inside the VM:

```
reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v GuardianX
type "%LOCALAPPDATA%\Programs\GuardianX\install_id.txt"
dir "%USERPROFILE%\.guardianx"
tasklist /fi "imagename eq GuardianX.exe"
```

For the SQLite dumps (no sqlite3.exe on a clean Win11 — use the installed bundle's Python, or copy
`epochs.sqlite` out and query it on the host):

```
SELECT key, value FROM client_state ORDER BY key;
SELECT session_id, status, started_at_ms, ended_at_ms, ended_reason FROM local_sessions ORDER BY started_at_ms;
SELECT COUNT(*) FROM epochs;
```

---

## 1. V11 — Fresh install, marker creation, first session

**Covers:** install-marker creation; consent recorded at Review→Confirm; collection starting only
after consent.

**Preconditions:** clean snapshot per §0.3; new installer from §0.2.

**Actions**
1. Run the new `GuardianX_Setup_v0.2.0.exe`. Accept the default folder. Tick the desktop icon.
   Leave "Launch GuardianX" ticked and finish.
2. Before touching the wizard: run `reg query … /v GuardianX` and
   `type "%LOCALAPPDATA%\Programs\GuardianX\install_id.txt"`.
3. Complete all 10 onboarding screens with **fictional** data. Accept the agreement. Choose "start
   with Windows". Press Finish on the Ready screen.
4. Find the shield (click the `^` arrow if hidden), right-click it, press **Start Session**.
5. Wait ~3 minutes so at least two epochs close. Right-click → **End Session**.

**Expected**
- Run value **absent** immediately after Setup; present as `"<exe path>"` only after Confirm.
- `install_id.txt` exists, is non-empty, and is a single short token.
- `client_state` holds `enrollment`, `autostart`, `onboarding_completed`, **`consent_version`,
  `consent_agreed_at`, `consent_install_id`** — and `consent_install_id` equals the file's contents.
- `consent_agreed_at` is an ISO-8601 UTC instant ending `+00:00`.
- One `local_sessions` row, `status='ended'`, with `started_at_ms` and `ended_at_ms` that are
  **wall-clock Unix milliseconds** (≈ 1.7–1.8 × 10¹²; a value near 10⁶–10⁹ means D12 regressed).
- `SELECT COUNT(*) FROM epochs` ≥ 2.
- `agent.log` shows `install check install_id_known=True` and `state … consent=valid`.

**Evidence:** screenshots of the Ready screen and the tray flyout (taken **before** focus leaves
it); the two command outputs; the three SQL dumps; `agent.log`.

**PASS iff** every bullet holds. **FAIL** if the Run value exists after Setup, the marker is
missing or empty, any consent key is absent, or the session timestamps are not wall clock.

---

## 2. V12 — Uninstall → reinstall → consent revalidation (the core NEW-A5 case)

**Covers:** reinstall must not inherit consent; participant data must survive.

**Preconditions:** V11 completed on this VM. **First record** `client_state`, the `local_sessions`
rows, `SELECT COUNT(*) FROM epochs`, and the contents of `install_id.txt`.

**Actions**
1. Right-click the shield → **Quit**. Confirm no `GuardianX.exe` remains.
2. Uninstall via Settings → Apps (or `unins000.exe`).
3. Run the **same** installer again. Accept defaults. Launch GuardianX.
4. Observe what appears before any tray interaction. Read the agreement and **accept** it.
5. Right-click the shield → **Start Session**. Wait ~2 minutes. **End Session**.

**Expected**
- After the uninstall: `%LOCALAPPDATA%\Programs\GuardianX` gone; `%USERPROFILE%\.guardianx`
  **still present** with `epochs.sqlite` and the same epoch count; Run value absent.
- After the reinstall, **before** accepting: the **agreement window appears on its own**, and no
  session can be started. `agent.log` shows `consent=install_changed` and a `--reconsent` child.
- `install_id.txt` now holds a **different** token than the one recorded in the preconditions.
- After accepting: `consent_install_id` equals the **new** token; `consent_agreed_at` is **later**
  than the value recorded in the preconditions; `enrollment` is **unchanged** (`dev-stub`).
- A **new** `local_sessions` row appears and **all earlier rows are still present and unchanged**.
- The earlier epoch rows are still present; the count only grows.

**Evidence:** screenshots of the agreement window appearing unprompted and of the tray state before
accepting; both `install_id.txt` values; before/after `client_state` and `local_sessions` dumps;
before/after epoch counts; `agent.log`.

**PASS iff** the agreement is shown unprompted, no collection was possible before accepting, the
marker changed, and no prior participant data was lost. **FAIL** if the tray offers Start Session
before the agreement is accepted — that is NEW-A5 unfixed.

---

## 3. V13 — Uninstall alone leaves participant data intact

**Covers:** D8 — data persistence is preserved; only the right to collect is revoked.

**Preconditions:** V12 completed. Record `~/.guardianx` file list with sizes and SHA-256.

**Actions**
1. Quit the agent. Uninstall. Do **not** reinstall.
2. Inspect `%LOCALAPPDATA%\Programs\GuardianX`, `%USERPROFILE%\.guardianx`, the Run value, and the
   Start Menu / desktop shortcuts.

**Expected**
- Program folder gone, including `install_id.txt` (the `[UninstallDelete]` entry) — if the folder
  remains **only** because that file survived, the uninstall logic is wrong.
- `%USERPROFILE%\.guardianx` present and **byte-identical** to the precondition hashes.
- Run value absent. Shortcuts gone.

**Evidence:** directory listings before/after with hashes; `reg query` output.

**PASS iff** the program is fully gone and participant data is untouched.

---

## 4. V14 — An installation that cannot identify itself refuses to run

**Covers:** D9 fail-closed; the "cannot establish identity" branch, which must **not** loop through
the consent screen.

**Preconditions:** reinstall (repeat V11 briefly) so a working install with consent exists.

**Actions**
1. Quit the agent.
2. Delete `%LOCALAPPDATA%\Programs\GuardianX\install_id.txt`.
3. Launch GuardianX from the Start Menu. Observe. Then check for processes and the tray.
4. Repeat the launch a second time.
5. Restore the installation by running Setup again, and confirm GuardianX works (the agreement is
   shown, accept it, Start Session succeeds).

**Expected**
- One message box saying GuardianX cannot confirm it was installed properly and asking for a
  reinstall. **No agreement window** (that would record another unverifiable consent and ask again
  forever).
- No `GuardianX.exe` remains; no tray icon; no new `local_sessions` row; epoch count unchanged.
- `agent.log` shows `install check install_id_known=False`.
- The second launch behaves identically — not a one-way lockout.
- After the repair in step 5, GuardianX is usable again.

**Evidence:** screenshot of the box; `tasklist` output; `agent.log`; epoch count and
`local_sessions` before/after.

**PASS iff** it refuses, explains, collects nothing, does not open the agreement, and recovers after
a proper reinstall.

---

## 5. V15 — G-2 in the shipped build: a failing tray action is visible

**Covers:** the whole point of G-2 — that a failure in the frozen, console-less process reaches the
participant.

**Preconditions:** a working install with valid consent (end of V14). Agent running, **no** session
active.

The honest difficulty: the shipped build has no switch for injecting a failure, so the failure must
be caused from outside. Making the buffer unwritable is the closest real-world analogue (a locked
or read-only buffer is exactly the case review G named).

**Actions**
1. Quit the agent.
2. Make the buffer unwritable: open an elevated prompt and
   `icacls "%USERPROFILE%\.guardianx\epochs.sqlite" /deny "%USERNAME%":(W)`.
3. Start GuardianX from the Start Menu. Note what appears.
4. If the agent reaches the tray, right-click → **Start Session**. Observe.
5. Restore access: `icacls "%USERPROFILE%\.guardianx\epochs.sqlite" /remove:d "%USERNAME%"`.
   Confirm a session can then be started and ended normally.

**Expected (either outcome is a pass, provided it is not silent)**
- **Either** the agent reports the failure at startup through a real message box and exits,
- **or** it reaches the tray and **Start Session produces a visible message box** naming that the
  session could not be started, with `agent.log` recording the exception type — and **no** session
  row and **no** collection.
- What must **not** happen: clicking Start Session changes nothing, shows nothing, and logs
  nothing. That is the pre-fix behaviour.
- After restoring permissions, normal operation resumes.

**Evidence:** screenshot of the message box; the `agent.log` lines spanning the attempt;
`local_sessions` showing no new row.

**PASS iff** the failure was visible on screen **and** named in the log. **FAIL** on silence.

> Also worth capturing opportunistically while the agent runs: right-click the shield and confirm
> the menu shows exactly one of Start Session / (Pause|Resume) / End Session appropriate to the
> state, and that the hover tooltip and the menu header agree. A disagreement is the F-4 residual
> and is recorded as cosmetic, not a V15 failure.

---

## 6. Collector cleanup after a failed startup — NOT a VM test

V15 covers the participant-visible half. The hook-cleanup half (Finding 3: a partial
`CollectorSession.start()` must leave no OS hook installed) **cannot be driven from the VM UI**: it
needs a hook-install failure injected mid-`start()`, which the shipped build offers no way to cause.
It is proven on the host by `test_a_mouse_hook_failure_leaves_no_keyboard_hook_installed` and six
other tests, and the independent verifier attacked it separately.

Stating it plainly rather than inventing a VM step for it: **this item is host-proven only, and no
VM action can raise its status.** If you want runtime proof in the frozen process it would need a
one-off instrumented build, which is extra scope and is not recommended now.

## 7. Outstanding earlier items — run in the same session if you can

V1–V10 (review G) are still unproven and cover F1–F5. V3, V4, V5, V6 and V7 in particular overlap
heavily with the steps above, so one VM session can discharge both sets. The full text is in
`.claude/phase2/reviews/G_final_adversarial.md` §5. Two notes:
- V5 (sign-out and `shutdown /r` with a session active, real hooks) is the only remaining proof for
  **NEW-A2/F3**, and it needs the shutdown to complete without an "app is preventing shutdown"
  screen.
- V9's tray screenshot must be taken **with the overflow flyout still open**; a previous kit made
  the operator dismiss it first, which invalidated the probe.

## 8. What a completed run would and would not establish

Would move to VERIFIED: NEW-A5's installer behaviour end to end (marker creation, uninstall
deletion, reinstall revalidation, data preservation), fail-closed refusal on an unidentifiable
install, and G-2's participant-visible failure reporting in the shipped process.

Would remain outstanding regardless: Finding 3's hook cleanup (§6), the nested modal-box
re-entrancy the verifier could not test, DPI 125/150 screenshots, and the D7 10-minute live
overhead profile of the shipped process — which is a separate gate item (OI-15) and should be run
on the **same** build so one set of hashes covers both.

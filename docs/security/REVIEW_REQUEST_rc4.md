# Review request — GuardianX 0.3.0-rc.4 security changes (2026-10-22)

**Status: PREPARED, NOT SENT, NOT PERFORMED.** Two different reviews, neither replaced by this session's own same-session review (`evidence/session_20261021/03_SAME_SESSION_REVIEW.md`, explicitly NOT independent):

1. **Independent project review (§0.6)** — a reviewer who did not write the code re-derives correctness and re-runs the focused tests. Any bounded reviewer may do it; the owner can ask for a reviewer subagent or a team member.
2. **P14 Cyber Security review** — policy P14: "Security-relevant changes SHALL be reviewed by a member of the Cyber Security team" before they are merged into the shared repository. This is the one mandatory external review. It does not block the build; it is required **before the code is merged into the shared repository** the backend team uses.

## What to review (security-sensitive files, with what to look for)
| Area | Files | Look for |
|---|---|---|
| Sealed storage (N4) | `agent/src/platform/{cng_aead,dpapi,data_key,folder_acl}.py`, `agent/src/buffer/sealed_store.py` | nonce reuse, AAD binding, key rotation order, fail-closed paths, data-loss paths (R-1 was one), backup retention |
| Launch integrity (N5) | `agent/src/platform/program_integrity.py`, `agent/tools/manifest_signing.py`, `agent/tools/build_dev.py` | signature over exact bytes, fail-closed, `INSTALLER_WRITTEN` completeness, key custody |
| Keyboard privacy (N6) | `agent/src/hooks/keyboard.py` (protected file, edited under owner approval O-1), `hooks/event_queue.py`, `features/keystrokes.py`, `platform/protected_context.py` | any path where a typed character survives past the hook; parity of features |
| Consent / withdrawal (N1, N7) | `agent/src/main.py`, `consent_gate.py`, `buffer/sqlite_store.py` (probe, deferred upgrade), `data_withdrawal.py`, `app/shell.py`, `installer/installer.iss` | access before consent, deletion order, installer `[Code]` |
| Logs / config / ids (N2, N10, N12) | `logsafe.py`, `ui/notify.py`, `config.py`, `platform/device_id.py` | secrets or paths in logs, `.env` reads |
| Integrity facts (N9) | `collector.py`, `measurement_settings.py`, the `epochs_integrity_readable` view | eligibility rule: unknown (NULL) = excluded |

## How to reproduce
`python -B -m pytest agent/tests -q -p no:cacheprovider -p nohook_plugin` with the no-hook plugin from `PHASE2_SESSION_PROMPT.md` Appendix C (plain pytest installs real keyboard/mouse hooks); run in a throwaway HOME. Evidence and mutation results: `.claude/security/evidence/session_20261021/` and `.../session_20261022/`.

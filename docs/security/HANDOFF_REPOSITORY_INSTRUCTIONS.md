# Backend handoff: the clean private repository and the installer — exact steps (owner actions)

*Nothing here has been done by an agent: no `git init`, commit, push, repository creation or visibility change. The old repository stays private and unshared.*

## 1. The tree (already built locally, scanned)
`python .claude/security/tools/make_handoff_tree.py <new empty folder>` copies **only** the explicit allow-list in that script — `agent/`, `shared/`, `server/`, the lock/ignore/compose files, `build_spec.html`/`implementation_plan.html` (only if their scan is clean), and the backend + security documents listed in its `DOC_MAP` — then scans the OUTPUT (forbidden paths, secrets, non-placeholder e-mail/phone, Build 4's contact details, the owner's and contacts' names, user-profile paths). It refuses an existing folder and a scan hit. It never copies: `.env`, databases, logs, `release/`, `.claude/` history, evidence, directive notes, real-data copies, or any `.exe`.
The built tree's file list and hashes are in its `MANIFEST.sha256`; the build record of this run is `evidence/session_20261022/`.

## 2. Create the private repository and push (you run these; ~2 minutes)
```powershell
cd <the handoff tree folder>
git init -b main
git add -A
git status            # read it: no .env, no .exe, no *.sqlite*, no release/
git commit -m "GuardianX 0.3.0-rc.4 development baseline for the backend team"
gh repo create <name> --private --source . --remote origin
gh repo view <name> --json visibility,isPrivate    # must say PRIVATE before the push
git push -u origin main
```
Then in the repository settings: **branch protection** on `main` (one reviewer per merge) and **secret scanning + push protection** (P14); invite the backend team as collaborators. Do not make it public. The pre-commit guard in `.pre-commit-config.yaml` needs `pip install pre-commit && pre-commit install` once per clone.

## 3. The installer (not through GitHub)
Policy P17: installers SHALL NOT be uploaded to online scanners, chat tools or cloud services — only hashes are shared. So **do not** attach it to a GitHub release or LFS. Hand `GuardianX_Setup_v0.3.0-rc.4.exe` over on removable media or in person; send the SHA-256 line in writing (`INSTALLER_TRANSFER.txt` beside the installer has the exact filename and hash). The receiver checks it with `Get-FileHash` and installs only on a dedicated Windows account or VM (`DEDICATED_ACCOUNT_SETUP_AND_SMOKE_TEST.md`).

## 4. Tell the backend team
Start with `README.md` (= `README_DEV_HANDOFF.md`): the state, known limitations and migration notes, then `docs/backend/*`. Everything on the server side is **PROPOSED**; the client has no network code, so nothing is integrated yet — the contracts say what it will send.

## Amendment 2026-10-22 (final pass, build 3) — use these in place of the build-2 names above
- **The tree to push:** `handoff/guardianx-dev-baseline-0.3.0-rc.4-build3/` (made by `python .claude/security/tools/make_handoff_tree.py <new empty folder>`, scanned; the earlier tree `handoff/guardianx-dev-baseline-0.3.0-rc.4/` is kept untouched). Its entry points are `README.md` and `docs/BACKEND_HANDOFF.md`. Suggested commit message: `GuardianX 0.3.0-rc.4 build 3 development baseline for the backend team`.
- **The installer hand-over** is the whole folder `release/0.3.0-rc.4.build3/distribution/`: the installer, `BUILD_IDENTITY.txt` (names the build by its installer and signed-manifest SHA-256), `PACKAGE_MANIFEST.txt`, `SHA256SUMS.txt`, `README.txt`, `INSTALLER_TRANSFER.txt` and `tester_kit/` (tester guide, smoke-test and keyboard-test procedures, the checker script, the probe window, the issue template). Direct transfer only; send the hash line in writing.
- **Still the owner's actions:** `git init`, commit, repository creation, push, branch protection, secret scanning, inviting collaborators. The assistant did none of them and changed no repository setting.
- **Evidence for this pass:** `.claude/security/evidence/session_20261022_final/` (`FINAL_REPORT.md`, `FINDINGS_REGISTER_FINAL.md`, `BUILD3_VERIFICATION_REPORT.md`, `EVIDENCE_MANIFEST_20261022_C.txt`).

---
## Amendment 2026-10-23 — the existing private repository was used
The owner's master execution directive named the **existing** GuardianX data-collection repository instead of a new one. It was identified from evidence (GitHub account `seifalaa111`, repository `GuardianX_GradProject`, visibility PRIVATE, one branch `docs/organize-data-collection-system`, content under `Data Collection System/`, two commits of 2026-10-09 whose message says "Add GuardianX Stage 1 data collection system, organised"). A read-only scan of its history found no `.env` path, no private-key block and no full contact detail. The current handoff tree was overlaid onto `Data Collection System/` byte-exactly (the repository's `.gitattributes` is `* -text`), `MANIFEST.sha256` was rewritten to cover the whole folder, and the result was pushed as a normal fast-forward (no force). The commit is named in section 11 of the primary artifact. Still the owner's: branch protection and secret scanning / push protection (not verified), inviting collaborators, and delivering the installer by USB — never through the repository.

## Amendment 2026-10-23 - the installer and the source were also attached to a GitHub Release
At the owner's explicit request ("push the latest build to GitHub", then "add all the source files of the build as well with the installer, as the tester might want to edit on the build") the build was also attached to Release `v0.3.0-rc.5.build1` (a DRAFT and pre-release on the private repository `seifalaa111/GuardianX_GradProject`; GitHub creates the git tag only when the owner publishes it).
- **Assets:** the installer `GuardianX_Setup_v0.3.0-rc.5.exe` (16,791,925 bytes, SHA-256 `92c43966547c4f89f0172b7a655c0fd27702539b18c05f3743e496a5ea6d663e`), `GuardianX_0.3.0-rc.5_build1_SOURCE_f9333c2.zip` (the text-only tree as published at the code commit, 261 files), `GuardianX_0.3.0-rc.5_build1_DISTRIBUTION_FILES_no_installer.zip` (`PACKAGE_MANIFEST.txt`, `SHA256SUMS.txt`, `BUILD_IDENTITY.txt`, `README.txt`, `INSTALLER_TRANSFER.txt`, `tester_kit/`) and `BUILD_IDENTITY.txt`. The hashes of all four are in the Release text and in the primary artifact (section 11).
- **Policy:** this departs from P17 ("installers SHALL NOT be uploaded ... only hashes are shared"). It is recorded as an owner decision; **no exception is registered** (the Security & GRC Lead role is unassigned; the exceptions register is empty). `INSTALLER_TRANSFER.txt` inside the build still states the P17 rule: the build's files are frozen, so the correction lives here and in the Release text.
- **The installer is still not in the repository** (`.gitignore` and the pre-commit guard still refuse `*.exe`); it is only a Release asset.
- **Visibility:** a draft is shown only to people who can push to the repository. To let read-only testers download it, the owner publishes the Release (the repository stays private); when the testers have the files the owner should delete the Release.
- **Verification:** the installer was downloaded back and its size and SHA-256 equal the local installer; for the three other files GitHub's stored digest equals the local hash; the zips were extracted into a new folder and compared byte for byte (0 differences), the tree's own `MANIFEST.sha256` verified (260 of 260) and the repository guard found nothing.
- **Editing the build:** files inside an installed copy cannot be edited (the signed manifest refuses them). The source can be edited and rebuilt only with the tester's own signing key; the steps are in the Release text and in the artifact (section 9). **A rebuild from the source zip was not executed.**

### Update 2026-10-23 (same day) - the rebuild from the source zip was run
The line above that says a rebuild from the source zip was not executed is superseded. A rebuild from a fresh extract of the SOURCE zip was run in a throw-away folder (build 99, with the owner's key store, deleted afterwards) and completed; details and limits are in `docs/security/REBUILD_FROM_SOURCE_ZIP_20261023.md`.
- **The unmodified zip does not rebuild as extracted.** The frozen build tool lists `release/` before creating it and copies four tester-kit documents from `.claude/security/`, which the text-only tree keeps under `docs/` and `.github/`. The Release text and the artifact (section 9) now carry the `mkdir` and `copy` lines that fix this; the tool itself was not changed.
- **Keep the extracted folder's own path under about 130 characters** (for example `C:/gx/`): two attempts from 128-character-deep folders failed in Inno Setup.
- **Not run:** the tester's own `create-key` and `set-public-key --replace` steps, the venv install, and any install or test of the rebuilt build.

# Build report — GuardianX 0.3.0-rc.5 build 101 (2026-10-27)

*Derived from rc.5 build 1. Built by the Security & GRC Lead (Cyber Security team) with the project's own build script, following the project lead's build instructions. **INTERNAL DEVELOPMENT BUILD — SYNTHETIC DATA ONLY — NOT FOR PARTICIPANTS.***

## Identity

| Item | Value |
|---|---|
| Build | GuardianX 0.3.0-rc.5 build 101 |
| Installer | `GuardianX_Setup_v0.3.0-rc.5.exe`, 16,918,815 bytes |
| **Installer SHA-256** | **`6eb82702294639f073eb357099adf6dd3d05bd37e33d41026d64b6d43a5170f2`** |
| `GuardianX.exe` SHA-256 | `0eb9e98b440969e0ac8f6d362ee05c58c49aec3c2b774d99c98a7c49b6a53b24` |
| Signed manifest SHA-256 | `83bf44679bff3d1bcfa6fc6813a069b1c9d1eebd22e8e85b12cdbf9220f39fc3` (an installed copy's `program_manifest.json` must hash to this) |
| Built (UTC) | 2026-10-27T15:41:50Z |
| Code signing | Installer and `GuardianX.exe` are NOT Authenticode-signed (RA-4) |
| Where to get it | `GuardianX_0.3.0-rc.5_build101_distribution.zip` on the private draft Release (RA-10); never re-upload it elsewhere |

**Not the same file as rc.5 build 1** (installer SHA-256 `92c43966…6d663e`). The two installers share a file name: identify them by hash only.

## What it was built from

- Source: `GuardianX_0.3.0-rc.5_build1_SOURCE_f9333c2.zip` from the draft Release.
- Changes applied before building (all from commit `5ce3640`): `requirements-build.lock` (setuptools 84.1.0, V1), `.env.example` (V2), `agent/tests/test_config.py`. **No program code (`agent/src`) was changed.**
- Manifest-signing key: a new development key created in the builder's own Windows key store (`manifest_signing.py create-key`), its public half written into `agent/src/platform/program_integrity.py` (`set-public-key --replace`). Build 101 therefore verifies with a different key from build 1.
- Build environment: Windows x64, Python 3.14.0, PyInstaller 6.22.3 and setuptools 84.1.0 installed from `requirements-build.lock` with `--require-hashes`, Inno Setup 6.7.3.

## Build checks (from `build_dev.py`)

| Step | Result |
|---|---|
| Preflight | ok |
| PyInstaller | exit 0 |
| Package check | PASS (forbidden files, TLS, UPX, contact details, secrets, source) |
| Manifest | signed and verified: 1,007 files |
| Tamper test | changed `GuardianX.exe` refused; deleted DLL refused; planted DLL refused |
| Inno Setup | exit 0 |
| Recheck | 3 `__pycache__` folders reported in the source folder (left by the key commands; removed after the build; not in the package) |

The tamper results are build-level evidence for finding N5 (Windows test W5 still applies to an installed copy).

**Not done for this build:** the full no-hook test suite (the changes do not touch program code; the two affected test files passed on 2026-10-25), and no installed-program checks.

## How to check a copy

```
Get-FileHash "path\GuardianX_Setup_v0.3.0-rc.5.exe" -Algorithm SHA256
```
The result must equal the installer SHA-256 above. Install only on a dedicated Windows account or a disposable VM (Policy P17). To check an installed copy, use the tester kit in the distribution folder:
```
powershell -ExecutionPolicy Bypass -File tester_kit\installed_checks.ps1 -PackageManifest PACKAGE_MANIFEST.txt -ExpectedManifestSha256 83bf44679bff3d1bcfa6fc6813a069b1c9d1eebd22e8e85b12cdbf9220f39fc3 -Out result.txt
```
Put the first line of `BUILD_IDENTITY.txt` and the installer SHA-256 in every test report.

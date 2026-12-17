# Rebuild from the SOURCE zip of the GitHub Release - check of 2026-10-23

**Why:** the owner asked that the source files of the build be attached next to the installer "as the tester might want to edit on the build". A zip that cannot be rebuilt would not do that, so the Release notes' rebuild steps were executed once from a fresh extract of the zip, in a throw-away folder. Nothing was installed or launched; the throw-away build (number 99) was deleted afterwards and is not distributed.

## What was run

| Step | Result |
|---|---|
| Extract `GuardianX_0.3.0-rc.5_build1_SOURCE_f9333c2.zip` (the file as uploaded) into a new folder | 261 files |
| Pre-build steps from the notes: `mkdir release`; `mkdir .claude\security`; copy the four tester-kit documents from `docs\` and `.github\` to `.claude\security\` | applied |
| `build_dev.py --build 99 --evidence-dir <new folder>` with the build interpreter (the hash-locked build environment) and the owner's key store | **exit 0** |
| PyInstaller build | exit 0 |
| `package_check.py` | PASS |
| Manifest signed and verified | 1,003 files |
| Tamper on copies: modified exe, deleted DLL, planted DLL | each refused |
| Inno Setup | exit 0; installer 16,790,878 bytes, SHA-256 `feab629696fd8a4800065cae77928be291173cddf878e6af9abe358925e514c8` (a different build from rc.5 build 1: new build number, new manifest signature) |
| `distribution\` | written, with the six tester-kit files; `BUILD_IDENTITY.txt` first line "GuardianX 0.3.0-rc.5 build 99" |
| Existing release trees unchanged; `__pycache__` folders in the repository | yes; 0 |

## What the check found

1. **The unmodified zip cannot be rebuilt as extracted.** From `build_dev.py` (read, not run): it lists the `release\` folder before creating its own (the tree has none), and after the installer is built it copies four tester-kit documents from `.claude\security\`, which the text-only tree keeps under `docs\` and `.github\` instead. A tester would wait through a full build and fail at the end. The build tool is frozen in source inventory v16, so the fix is in the instructions (the `mkdir` and `copy` lines), not in the tool. The mapping used is the one in `make_handoff_tree.py`.
2. **Path length.** A first attempt from a scratch folder 128 characters deep, and a second one through a drive-letter alias that Python resolved back to the same long path, both failed in Inno Setup with "The system cannot find the path specified": the deepest packaged file is about 100 characters inside the extracted folder and Inno Setup adds `agent\installer\..\..\` (22 more). The extracted folder's own path must stay under about 130 characters. A third attempt from a 41-character path succeeded.

## What was not run

- The tester's own key steps: `manifest_signing.py create-key` and `set-public-key --replace` (they create a key in, and edit the source of, the machine they run on). The build used the owner's existing key, which the tester cannot have: it is non-exportable.
- `python -m venv` plus the hash-locked install of the build lock (the existing build environment was used).
- Any install, launch or test of the throw-away build.

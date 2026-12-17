"""Builds an INTERNAL DEVELOPMENT build of GuardianX end to end (owner decision 2026-10-22). Build-time tool, never
bundled. It refuses to overwrite anything, never launches the built program and never installs it.

Run from the repository root, with the hash-locked build interpreter (PyInstaller 6.22.3 from requirements-build.lock):
    <build venv>\\Scripts\\python.exe agent\\tools\\build_dev.py --build 1 --evidence-dir <empty new folder>

Steps (each stops the build on failure):
  0 preflight   version from installer.iss; release\\<version>.build<N> must not exist; the compiled-in manifest public key
                must be the key in this user's key store; hashes of every existing release tree are taken
  1 pyinstaller one-folder build into release\\<version>.build<N>\\app and \\work using the repository spec
  2 package     package_check.py on the built folder + PYZ (forbidden files, TLS, UPX, contacts, shapes, secrets, source)
  3 sign        program_manifest.json + .sig written over the final folder, verified with the compiled-in key
  4 tamper      modify / delete / plant-a-DLL on scratch copies of the signed folder; each must be refused
  5 installer   Inno Setup through Python (Git Bash rewrites /options), output release\\<version>.build<N>\\installer
  6 package     distribution\\: installer copy, SHA256SUMS.txt, PACKAGE_MANIFEST.txt, README.txt, INSTALLER_TRANSFER.txt
  7 recheck     existing release trees unchanged; no __pycache__ in the repository; installer and executable unsigned (reported)
Evidence (logs, JSON of hashes) goes to --evidence-dir.
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).absolute().parents[2]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).absolute().parent))

import manifest_signing as ms  # noqa: E402
import package_check as pc  # noqa: E402
from agent.src.platform import program_integrity as integrity  # noqa: E402

ISCC = next(
    (p for p in (
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    ) if p.is_file()),
    Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
)
PYINSTALLER_PIN = re.compile(r"^pyinstaller==([0-9.]+)", re.M)

# Small text files copied into distribution\tester_kit\ so a tester holding only the removable media has everything
# (the installer itself is never uploaded anywhere; these files are text and may be read anywhere).
TESTER_KIT = (
    "agent/tools/installed_checks.ps1",
    "agent/tools/protected_field_probe.ps1",
    "docs/TESTER_GUIDE.md",
    "docs/security/DEDICATED_ACCOUNT_SETUP_AND_SMOKE_TEST.md",
    "docs/KEYBOARD_PROTECTED_FIELD_TEST.md",
    ".github/ISSUE_TEMPLATE/test_report.md",
)

OPEN_FINDINGS = ("N1 (installed uninstall test), N2 (secret rotation record), N3 (study-team contact route), N4 (installed "
                 "encryption check), N5 (no Authenticode certificate; development manifest key only), N6 (rulings Q1-Q6; "
                 "browser/UWP password fields and private windows are not detected), N7 (ethics approval and signed "
                 "consent forms), N9 (clock tolerance provisional), N10, N11 (no server), N13, N14, N15 (ROPA), N16")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_hash(root):
    """One hash per file under root, as {relative path: sha256}."""
    return {p.relative_to(root).as_posix(): sha(p) for p in sorted(Path(root).rglob("*")) if p.is_file()}


def read_version():
    iss = (REPO_ROOT / "agent" / "installer" / "installer.iss").read_text(encoding="utf-8")
    return re.search(r'^#define MyAppVersion "([^"]+)"', iss, re.M).group(1)


class Log:
    def __init__(self, path):
        self.path = Path(path)

    def __call__(self, msg):
        line = f"[{datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%SZ')}] {msg}"
        # The repository path is non-ASCII and a redirected console may be cp1252: never let printing stop a build.
        print(line.encode(sys.stdout.encoding or "utf-8", errors="replace").decode(sys.stdout.encoding or "utf-8"), flush=True)
        with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(line + "\n")


def run(cmd, log, cwd=REPO_ROOT, shell=False):
    log("run: " + (cmd if isinstance(cmd, str) else " ".join(str(c) for c in cmd)))
    p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, shell=shell,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    try:
        out = p.stdout.decode("utf-8")
    except UnicodeDecodeError:
        out = p.stdout.decode("mbcs", errors="replace")
    Path(log.path).with_name(f"step_{len(list(Path(log.path).parent.glob('step_*.txt'))) + 1:02d}_output.txt").write_text(
        out.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
    log(f"exit {p.returncode}")
    if p.returncode != 0:
        print(out[-2500:])
        raise SystemExit(f"step failed with exit code {p.returncode}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", type=int, required=True)
    ap.add_argument("--evidence-dir", required=True)
    a = ap.parse_args(argv)

    version = read_version()
    name = f"{version}.build{a.build}"
    rel = REPO_ROOT / "release" / name
    ev = Path(a.evidence_dir)
    assert not rel.exists(), f"{rel} already exists; a build never overwrites"
    ev.mkdir(parents=True, exist_ok=False)
    log = Log(ev / "build_log.txt")
    log(f"build {name}; interpreter {sys.executable}")

    # 0 preflight ------------------------------------------------------------------------------------------------
    import PyInstaller

    pin = PYINSTALLER_PIN.search((REPO_ROOT / "requirements-build.lock").read_text(encoding="utf-8")).group(1)
    assert PyInstaller.__version__ == pin, f"PyInstaller {PyInstaller.__version__} is not the locked {pin}"
    assert integrity.PUBLIC_KEY_HEX, "no manifest public key is compiled into program_integrity.py"
    key = ms.persisted_key()
    try:
        assert key.public() == bytes.fromhex(integrity.PUBLIC_KEY_HEX), "the compiled-in public key is not this key store's"
    finally:
        key.close()
    assert ISCC.is_file(), "Inno Setup 6 is not installed"
    before = {}
    (REPO_ROOT / "release").mkdir(exist_ok=True)
    for d in sorted((REPO_ROOT / "release").iterdir()):
        if d.is_dir():
            before[d.name] = tree_hash(d)
    log(f"preflight ok; {sum(len(v) for v in before.values())} files in {len(before)} existing release trees hashed")

    # 1 pyinstaller ----------------------------------------------------------------------------------------------
    rel.mkdir(parents=True)
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(rel / "app"), "--workpath",
         str(rel / "work"), str(REPO_ROOT / "agent" / "installer" / "guardianx.spec")], log)
    app = rel / "app" / "GuardianX"
    pyz = rel / "work" / "guardianx" / "PYZ-00.pyz"
    assert (app / "GuardianX.exe").is_file() and pyz.is_file()

    # 2 package checks ------------------------------------------------------------------------------------------
    report = pc.run_all(app, pyz)
    (ev / "package_check_before_signing.json").write_text(json.dumps(report, indent=2), encoding="utf-8", newline="\n")
    log(f"package_check PASS={report['PASS']}")
    if not report["PASS"]:
        raise SystemExit("package check failed; see package_check_before_signing.json")

    # 3 sign ---------------------------------------------------------------------------------------------------
    key = ms.persisted_key()
    try:
        listed = ms.sign_app_dir(app, key)
    finally:
        key.close()
    log(f"manifest signed and verified: {listed} files")

    # 4 tamper copies --------------------------------------------------------------------------------------------
    outcomes = {}
    for kind in ("modify", "delete", "plant_dll"):
        scratch = Path(tempfile.mkdtemp(prefix="gx_tamper_"))
        try:
            copy = scratch / "GuardianX"
            shutil.copytree(app, copy)
            if kind == "modify":
                target = copy / "GuardianX.exe"
                target.write_bytes(target.read_bytes() + b"\x00")
            elif kind == "delete":
                next(p for p in sorted(copy.rglob("*.dll"))).unlink()
            else:
                (copy / "_internal" / "planted.dll").write_bytes(b"MZ planted")
            try:
                integrity.verify_program_files(copy)
                outcomes[kind] = "ACCEPTED (BAD)"
            except integrity.IntegrityError as exc:
                outcomes[kind] = f"refused: {exc}"
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    log("tamper results: " + json.dumps(outcomes))
    assert all(v.startswith("refused") for v in outcomes.values()), outcomes
    assert integrity.verify_program_files(app) == listed

    # 5 installer ------------------------------------------------------------------------------------------------
    outdir = rel / "installer"
    outdir.mkdir()
    cmd = f'"{ISCC}" /DReleaseDir="..\\..\\release\\{name}" /O"{outdir}" agent\\installer\\installer.iss'
    run(cmd, log)
    installer = outdir / f"GuardianX_Setup_v{version}.exe"
    assert installer.is_file()

    # 6 distribution ---------------------------------------------------------------------------------------------
    dist = rel / "distribution"
    dist.mkdir()
    shutil.copyfile(installer, dist / installer.name)
    installer_hash, exe_hash = sha(installer), sha(app / "GuardianX.exe")
    assert sha(dist / installer.name) == installer_hash
    files = tree_hash(app)
    (ev / "package_files_sha256.txt").write_text("\n".join(f"{h} *./{p}" for p, h in files.items()) + "\n", encoding="utf-8", newline="\n")
    built = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    status = "INTERNAL DEVELOPMENT BUILD - SYNTHETIC DATA ONLY - NOT FOR PARTICIPANTS"
    kit = dist / "tester_kit"
    kit.mkdir()
    for rel_src in TESTER_KIT:
        shutil.copyfile(REPO_ROOT / rel_src, kit / Path(rel_src).name)
    manifest_hash = sha(app / "program_manifest.json")
    (dist / "SHA256SUMS.txt").write_text(
        f"{installer_hash} *{installer.name}\n"
        + "".join(f"{sha(kit / Path(r).name)} *tester_kit/{Path(r).name}\n" for r in TESTER_KIT),
        encoding="utf-8", newline="\n")
    # The executable's version text is identical for every build of one version; the signed manifest is not, so its hash
    # (and the installer's) is what names THIS build in a test report.
    (dist / "BUILD_IDENTITY.txt").write_text(
        f"GuardianX {version} build {a.build}\n{status}\n\n"
        f"Installer ............... {installer.name}   {installer.stat().st_size:,} bytes\n"
        f"Installer SHA-256 ....... {installer_hash}\n"
        f"GuardianX.exe SHA-256 ... {exe_hash}\n"
        f"Signed manifest SHA-256 . {manifest_hash}   (an installed copy's program_manifest.json must hash to this)\n"
        f"Built (UTC) ............. {datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}\n"
        f"Code signing ............ the installer and GuardianX.exe are NOT Authenticode-signed (project scope decision)\n\n"
        f"Check an installed copy, bound to this build:\n"
        f"  powershell -ExecutionPolicy Bypass -File tester_kit\\installed_checks.ps1 -PackageManifest PACKAGE_MANIFEST.txt "
        f"-ExpectedManifestSha256 {manifest_hash} -Out result.txt\n"
        f"Put the first line of this file and the Installer SHA-256 in every test report.\n", encoding="utf-8", newline="\r\n")
    (dist / "PACKAGE_MANIFEST.txt").write_text(
        f"GuardianX {version} (build {a.build}) - PACKAGE MANIFEST\n{status}\n\n"
        f"Installer ........ {installer.name}   SHA-256 {installer_hash}   {installer.stat().st_size:,} bytes\n"
        f"Executable ....... GuardianX.exe       SHA-256 {exe_hash}   {(app / 'GuardianX.exe').stat().st_size:,} bytes\n"
        f"Files installed .. {len(files)} (per-file SHA-256 below; program_manifest.json/.sig are the signed list the program "
        f"checks at every start)\nBuilt (UTC) ...... {built}\nToolchain ........ Python {sys.version.split()[0]}, "
        f"PyInstaller {PyInstaller.__version__} (onedir), Inno Setup 6\n"
        f"Signing .......... NOT Authenticode-signed; program files are covered by a development manifest key\n\n"
        + "\n".join(f"{h} *./{p}" for p, h in files.items()) + "\n", encoding="utf-8", newline="\r\n")
    (dist / "README.txt").write_text(
        f"GuardianX {version} (build {a.build})\n{status}\n{'=' * 78}\n\n"
        "This is the client baseline for backend development. It is NOT authorised for study participants.\n\n"
        "  * Use SYNTHETIC / TEST data only. Do not type real personal data into it.\n"
        "  * Install and run it only on a DEDICATED Windows account or a disposable VM (policy P17), never an everyday account.\n"
        "  * It is not connected to any server: the enrollment step is a development stub.\n"
        "  * It is not code-signed; Windows may warn. The program checks its own files against a signed manifest at every\n"
        "    start and refuses to run if one was changed.\n"
        "  * The agreement shown in setup is an illustrative draft, not approved for participants.\n\n"
        f"Open findings (NOT compliant with the security policy until closed): {OPEN_FINDINGS}.\n\n"
        "Documents: see README_DEV_HANDOFF.md in the source repository (known limitations, migration notes, contracts).\n"
        f"Verify the download: SHA-256 of {installer.name} must equal the value in SHA256SUMS.txt.\n", encoding="utf-8", newline="\r\n")
    (dist / "INSTALLER_TRANSFER.txt").write_text(
        f"How to hand over the installer (policy P17: installers SHALL NOT be uploaded to online scanners, chat tools or "
        f"cloud services; only hashes are shared)\n\n"
        f"1. Copy {installer.name} (and, beside it, the small text files BUILD_IDENTITY.txt, PACKAGE_MANIFEST.txt, SHA256SUMS.txt\n"
        f"   and README.txt and the tester_kit folder of the distribution folder) to removable media or hand them over in person.\n"
        f"   Do NOT upload it to GitHub (releases or LFS), e-mail, a chat tool or a cloud drive.\n"
        f"2. Send the receiver ONLY this line, in writing: {installer_hash}  {installer.name}\n"
        f"3. The receiver runs  Get-FileHash .\\{installer.name} -Algorithm SHA256  and compares. A different value means the\n"
        f"   file was changed or damaged: do not run it.\n"
        f"4. The receiver installs it on a dedicated Windows account or a disposable VM only.\n", encoding="utf-8", newline="\r\n")

    # 7 recheck --------------------------------------------------------------------------------------------------
    after = {d.name: tree_hash(d) for d in sorted((REPO_ROOT / "release").iterdir()) if d.is_dir() and d.name != name}
    assert after == before, "an existing release tree changed during the build"
    pyc = [p for p in (REPO_ROOT / "agent").rglob("__pycache__")] + [p for p in (REPO_ROOT / "shared").rglob("__pycache__")]
    result = {
        "version": version, "build": a.build, "release_dir": f"release/{name}", "installer": f"release/{name}/installer/{installer.name}",
        "installer_sha256": installer_hash, "installer_bytes": installer.stat().st_size, "executable_sha256": exe_hash,
        "manifest_sha256": manifest_hash,
        "files_in_program_folder": len(files), "manifest_files_listed": listed, "tamper": outcomes,
        "existing_release_trees_unchanged": True, "pycache_dirs_in_repo": len(pyc),
        "authenticode": {"installer": bool(pc.signature_report(installer.parent).get(installer.name)),
                         "executable": bool(pc.signature_report(app).get("GuardianX.exe"))},
        "built_utc": built,
    }
    (ev / "build_result.json").write_text(json.dumps(result, indent=2), encoding="utf-8", newline="\n")
    log("DONE " + json.dumps({k: result[k] for k in ("installer", "installer_sha256", "pycache_dirs_in_repo")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

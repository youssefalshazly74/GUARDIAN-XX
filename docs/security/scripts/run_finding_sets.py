"""Re-runs the automated test set of each finding on the FINAL source (directive 7: do not carry statuses over) and writes the counts.
Every run uses the no-hook plugin and a throw-away profile folder. Refuses to overwrite OUT.
Usage (repository root):  python -B run_finding_sets.py SCRATCH_HOME_DIR PLUGIN_DIR OUT.txt"""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

home, plugin, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
if out.exists():
    sys.exit(f"refusing to overwrite {out}")
home.mkdir(parents=True, exist_ok=True)
(home / "AppData" / "Local").mkdir(parents=True, exist_ok=True)

A, S = "agent/tests/test_", "server/tests/test_"
SETS = {
    "N1": ("withdrawal, uninstall offer, installer script, sealed store, failure paths",
           [A + "o5_withdrawal_and_uninstall", A + "n1_uninstall_offer", A + "installer_script", A + "n4_sealed_store", A + "n1_n4_failure_paths"]),
    "N2": ("configuration, pre-commit guard, build hygiene, secret-leak scans",
           [A + "config", A + "precommit_guard", A + "n14_build_hygiene", A + "secrets_leak"]),
    "N3": ("contact details", [A + "no_real_contacts", A + "app_shell"]),
    "N4": ("primitives, sealed store, failure paths", [A + "n4_primitives", A + "n4_sealed_store", A + "n1_n4_failure_paths"]),
    "N5": ("integrity, signing, package check", [A + "n5_integrity", A + "manifest_signing", A + "package_check"]),
    "N6": ("keyboard privacy, protected context, final checks", [A + "keyboard_privacy", A + "protected_context", A + "n6_final_checks"]),
    "N7": ("consent before access, consent gate, agreement", [A + "n7_consent_before_access", A + "consent_gate", A + "phase5_agreement"]),
    "N8": ("credential rules, setup flow, enrollment foundations, development-stub copy, server recovery core",
           [A + "credential_rules", A + "stage42_setup", A + "stage42_foundations", A + "phase5_dev_stub_copy", S + "recovery_core"]),
    "N9": ("integrity facts, configuration, buffer migration", [A + "n9_integrity_facts", A + "config", A + "buffer_migration"]),
    "N10": ("log sanitising, lifecycle diagnostics, console output", [A + "logsafe", A + "lifecycle_diagnostics", A + "phase6_console_output"]),
    "N11": ("server recovery core (throttling, no permanent lock)", [S + "recovery_core"]),
    "N12": ("device identifier", [A + "device_id", A + "stage42_foundations"]),
    "N14": ("build hygiene, package check", [A + "n14_build_hygiene", A + "package_check"]),
    "N16": ("shared-account notice, agreement", [A + "n16_shared_account", A + "phase5_agreement"]),
}
FILES = [A + "credential_rules", S + "recovery_core", A + "stage42_setup"]


def run(modules):
    files = [m + ".py" for m in modules]
    missing = [f for f in files if not Path(f).is_file()]
    if missing:
        raise SystemExit(f"missing test files: {missing}")
    env = {k: v for k, v in os.environ.items() if k != "GUARDIANX_DEV_DOTENV"}
    env.update(PYTHONDONTWRITEBYTECODE="1", HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(home / "AppData" / "Local"),
               PYTHONPATH=str(plugin))
    t0 = time.time()
    r = subprocess.run([sys.executable, "-B", "-m", "pytest", *files, "-q", "--no-header", "-p", "no:cacheprovider", "-p", "nohook_plugin"],
                       env=env, capture_output=True, text=True, timeout=1500)
    tail = [l for l in (r.stdout or "").strip().splitlines() if re.search(r"\b(passed|failed)\b.* in [\d.]+s", l)]
    return r.returncode, (tail[-1].strip() if tail else (r.stdout or r.stderr)[-300:]), round(time.time() - t0, 1)


lines = ["Per-finding automated test sets, re-run on the final source of 0.3.0-rc.5 build 1 (2026-10-23). Each set = the listed test modules.", ""]
for fid, (label, mods) in SETS.items():
    code, summary, secs = run(mods)
    lines.append(f"{fid} ({label}): {summary}" + ("" if code == 0 else "   <-- NONZERO EXIT"))
    print(lines[-1], flush=True)
lines.append("")
for f in FILES:
    code, summary, secs = run([f])
    name = Path(f).name
    lines.append(f"FILE {name}: {summary}")
    print(lines[-1], flush=True)
out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
print("wrote", out)

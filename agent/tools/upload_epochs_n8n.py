"""Read-only uploader that reads GuardianX's sealed local buffer (epochs.gxdb) in memory
and POSTs new epochs as anonymous JSON batches to an n8n Webhook over HTTPS.

Design & security guarantees:
- Strictly READ-ONLY on %USERPROFILE%\\.guardianx\\epochs.gxdb (safe while GuardianX is running).
- Never writes plaintext CSV/JSON copies of epoch data to disk.
- Contains zero PII: sends only the random device_id, opaque session_id, batch_id,
  the 12 behavioral features, timestamps, and integrity flags.
- Tracks uploaded batch_ids in %LOCALAPPDATA%\\GuardianX\\n8n_upload_state.json so repeated
  runs only send new epochs (and n8n also deduplicates on batch_id).
- Enforces HTTPS by default (use --allow-insecure-local only for http://localhost / 127.0.0.1 testing).
- Uses Python standard library only (no pip install required).

Usage (from the repository root, as the Windows account that ran GuardianX):
    python -B agent/tools/upload_epochs_n8n.py [--config n8n/n8n_upload_config.json]
    python -B agent/tools/upload_epochs_n8n.py --dry-run
    python -B agent/tools/upload_epochs_n8n.py --url https://your-n8n/webhook/guardianx/epochs --token SECRET
"""

import argparse
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.src.buffer import sealed_store  # noqa: E402

SCHEMA_VERSION = 1
CLIENT_VERSION = "0.3.0-rc.5"
DEFAULT_DATA_DIR = Path.home() / ".guardianx"
DEFAULT_CONFIG_PATH = REPO_ROOT / "n8n" / "n8n_upload_config.json"
DEFAULT_STATE_PATH = (
    Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    / "GuardianX"
    / "n8n_upload_state.json"
)

EPOCH_COLUMNS = (
    "batch_id",
    "session_id",
    "epoch_start_ms",
    "epoch_end_ms",
    "epoch_start_wall_ms",
    "epoch_end_wall_ms",
    "click_rate_single",
    "click_rate_double",
    "scroll_px_s",
    "typing_wpm",
    "typing_error_rate",
    "active_time_s",
    "ram_pct",
    "app_category",
    "app_state",
    "keyboard_latency_ms",
    "mouse_idle_s",
    "heatmap_grid",
    "sensor_integrity_flag",
    "integrity_reasons",
    "injected_event_count",
    "clock_drift_ms",
    "clock_flag",
    "protected_pause_ms",
    "settings_hash",
)


def _parse_json_field(value, fallback):
    if value is None:
        return fallback
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return fallback


def load_epochs_from_sealed(data_dir, only_eligible=False):
    """Reads device_id and all epoch rows from epochs.gxdb strictly in memory (read-only)."""
    data_dir = Path(data_dir)
    sealed = data_dir / "epochs.gxdb"
    if not sealed.is_file():
        raise FileNotFoundError(f"No sealed buffer found at {sealed}")

    plain, _key_version = sealed_store.unseal_bytes(sealed.read_bytes(), data_dir)
    conn = sealed_store._deserialize(plain)
    try:
        dev_row = conn.execute(
            "SELECT value FROM client_state WHERE key = 'device_id'"
        ).fetchone()
        device_id = dev_row[0] if dev_row else "unknown-device"

        have = {r[1] for r in conn.execute("PRAGMA table_info(epochs)")}
        has_view = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='view' AND name='epochs_integrity_readable'"
            ).fetchone()
        )

        rows = []
        for r in conn.execute("SELECT rowid, * FROM epochs ORDER BY rowid"):
            item = {c: (r[c] if c in have else None) for c in EPOCH_COLUMNS}
            item["heatmap_grid"] = _parse_json_field(item["heatmap_grid"], {})
            item["integrity_reasons"] = _parse_json_field(item["integrity_reasons"], [])

            eligible = None
            if has_view:
                hit = conn.execute(
                    "SELECT training_eligible FROM epochs_integrity_readable WHERE buffer_seq = ?",
                    (r["rowid"],),
                ).fetchone()
                eligible = int(hit[0]) if hit and hit[0] is not None else 0
            item["training_eligible"] = eligible

            if only_eligible and eligible != 1:
                continue
            rows.append(item)

        return device_id, rows
    finally:
        conn.close()


def load_upload_state(state_path):
    p = Path(state_path)
    if not p.is_file():
        return {"uploaded_batch_ids": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("uploaded_batch_ids"), list):
            return data
    except (OSError, ValueError):
        pass
    return {"uploaded_batch_ids": []}


def save_upload_state(state_path, uploaded_ids):
    p = Path(state_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "uploaded_batch_ids": sorted(set(uploaded_ids)),
        "updated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
    }
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def validate_webhook_url(url, allow_insecure_local=False):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https" and parsed.netloc:
        return
    if (
        allow_insecure_local
        and parsed.scheme == "http"
        and parsed.hostname in ("localhost", "127.0.0.1")
    ):
        return
    raise ValueError(
        "Webhook URL must use https:// (pass --allow-insecure-local only for http://localhost testing)."
    )


def post_batch(url, token, device_id, batch_epochs, timeout=30, retries=3):
    body = {
        "schema_version": SCHEMA_VERSION,
        "device_id": device_id,
        "client_version": CLIENT_VERSION,
        "sent_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "epochs": batch_epochs,
    }
    raw = json.dumps(body).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": f"GuardianX-Uploader/{CLIENT_VERSION}",
    }
    if token:
        headers["X-GuardianX-Token"] = token

    last_err = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, data=raw, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = resp.status
                resp_text = resp.read().decode("utf-8", errors="replace")
                if 200 <= status < 300:
                    try:
                        parsed = json.loads(resp_text) if resp_text.strip() else {}
                    except ValueError:
                        parsed = {"raw": resp_text[:200]}
                    return status, parsed
                last_err = RuntimeError(f"HTTP {status}: {resp_text[:300]}")
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            if 400 <= exc.code < 500:
                raise RuntimeError(f"HTTP {exc.code}: {err_body[:300]}") from None
            last_err = RuntimeError(f"HTTP {exc.code}: {err_body[:300]}")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = exc
        if attempt < retries:
            time.sleep(min(2 ** (attempt - 1), 8))
    raise RuntimeError(f"Upload failed after {retries} attempts: {last_err}")


def resolve_config(args):
    cfg = {}
    cfg_path = Path(args.config) if args.config else DEFAULT_CONFIG_PATH
    if cfg_path.is_file():
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

    url = (
        args.url
        or os.environ.get("GUARDIANX_N8N_WEBHOOK_URL")
        or cfg.get("webhook_url", "")
    ).strip()
    token = (
        args.token
        or os.environ.get("GUARDIANX_N8N_TOKEN")
        or cfg.get("auth_token", "")
    ).strip()
    allow_insecure = bool(
        args.allow_insecure_local or cfg.get("allow_insecure_local", False)
    )
    return url, token, allow_insecure


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Read-only uploader from GuardianX epochs.gxdb to an n8n Webhook"
    )
    ap.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    ap.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    ap.add_argument("--state-file", default=str(DEFAULT_STATE_PATH))
    ap.add_argument("--url", help="n8n Webhook URL (overrides config file)")
    ap.add_argument("--token", help="Shared X-GuardianX-Token secret (overrides config file)")
    ap.add_argument("--batch-size", type=int, default=50)
    ap.add_argument("--only-eligible", action="store_true", help="Upload only rows where training_eligible == 1")
    ap.add_argument("--resend-all", action="store_true", help="Ignore local uploaded state and send all epochs")
    ap.add_argument("--dry-run", action="store_true", help="Decrypt and preview payload summary without uploading")
    ap.add_argument("--allow-insecure-local", action="store_true", help="Allow http://localhost or http://127.0.0.1 for local testing")
    ap.add_argument("--allow-no-token", action="store_true", help="Allow uploading without X-GuardianX-Token header")
    args = ap.parse_args(argv)

    try:
        device_id, all_epochs = load_epochs_from_sealed(
            args.data_dir, only_eligible=args.only_eligible
        )
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}")
        return 2
    except sealed_store.SealedStoreError as exc:
        print(
            f"ERROR: Could not decrypt epochs.gxdb ({exc}). "
            "Run this on the same Windows account that ran GuardianX."
        )
        return 2

    state = load_upload_state(args.state_file)
    already_sent = set() if args.resend_all else set(state["uploaded_batch_ids"])
    pending = [e for e in all_epochs if e["batch_id"] not in already_sent]
    eligible_count = sum(1 for e in pending if e.get("training_eligible") == 1)

    print(f"Device ID (anonymous) : {device_id[:16]}...")
    print(f"Total epochs in file  : {len(all_epochs)}")
    print(f"Already uploaded      : {len(all_epochs) - len(pending)}")
    print(f"Pending upload        : {len(pending)} ({eligible_count} training-eligible)")

    if not pending:
        print("Nothing new to upload.")
        return 0

    if args.dry_run:
        sample = pending[0]
        print("\n--- DRY RUN (no network request sent) ---")
        print("Sample epoch payload:")
        print(json.dumps(sample, indent=2))
        return 0

    url, token, allow_insecure = resolve_config(args)
    if not url or "YOUR-N8N-DOMAIN" in url:
        print(
            "\nERROR: n8n webhook_url is not configured.\n"
            f"Copy n8n\\n8n_upload_config.example.json to {DEFAULT_CONFIG_PATH}\n"
            "and fill in your n8n Webhook URL and auth_token (or pass --url and --token)."
        )
        return 1

    try:
        validate_webhook_url(url, allow_insecure_local=allow_insecure)
    except ValueError as exc:
        print(f"ERROR: {exc}")
        return 1

    if not token and not args.allow_no_token:
        print(
            "ERROR: auth_token is empty. Set auth_token in n8n_upload_config.json "
            "or pass --token (or --allow-no-token if your webhook uses another auth method)."
        )
        return 1

    batch_size = max(1, args.batch_size)
    uploaded_now = 0
    tracked = set(state["uploaded_batch_ids"])

    for start in range(0, len(pending), batch_size):
        chunk = pending[start : start + batch_size]
        status, resp = post_batch(url, token, device_id, chunk)
        for row in chunk:
            tracked.add(row["batch_id"])
        save_upload_state(args.state_file, tracked)
        uploaded_now += len(chunk)
        print(
            f"Uploaded batch {start // batch_size + 1}: {len(chunk)} epoch(s) "
            f"(HTTP {status}, response={json.dumps(resp)})"
        )

    print(f"\nSUCCESS: Uploaded {uploaded_now} new epoch(s) to n8n.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

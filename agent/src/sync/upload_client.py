"""Automatic background epoch uploader (GuardianX -> n8n Webhook -> Supabase).

Runs inside the GuardianX agent process as a low-overhead daemon thread:
- Checks for unsent epochs via store.select_upload_candidates(limit=50)
- Sends anonymous JSON batches over HTTPS (Windows OS root trust store via ssl.create_default_context)
- Marks acknowledged rows sent via store.mark_sent(batch_id)
- Runs automatically every 30 minutes (default 1800s), once shortly after startup, and
  attempts a quick final flush when GuardianX exits.
- Consent-gated: never reads or sends epochs until the participant's agreement is valid
  and any deferred buffer upgrade has completed.
- Stays completely inert when no upload configuration is bundled or configured (e.g. unit tests).
"""

import datetime
import json
import os
import ssl
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from agent.src.ui import notify

SCHEMA_VERSION = 1
CLIENT_VERSION = "0.3.0-rc.5"
DEFAULT_UPLOAD_INTERVAL_S = 1800  # 30 minutes
DEFAULT_STARTUP_DELAY_S = 15
DEFAULT_BATCH_SIZE = 50
MAX_BATCHES_PER_PASS = 20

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


def _compute_training_eligible(row_dict):
    """Mirrors BACKEND_HANDOFF §C.8 invariant #2 (NULL = unknown -> 0)."""
    flag = row_dict.get("sensor_integrity_flag")
    injected = row_dict.get("injected_event_count")
    clock_flag = row_dict.get("clock_flag")
    pause_ms = row_dict.get("protected_pause_ms")
    settings_hash = row_dict.get("settings_hash")
    if (
        flag == 0
        and injected == 0
        and clock_flag == 0
        and pause_ms == 0
        and settings_hash is not None
    ):
        return 1
    return 0


def _row_to_payload(row):
    keys = set(row.keys())
    item = {c: (row[c] if c in keys else None) for c in EPOCH_COLUMNS}
    item["heatmap_grid"] = _parse_json_field(item["heatmap_grid"], {})
    item["integrity_reasons"] = _parse_json_field(item["integrity_reasons"], [])
    item["training_eligible"] = _compute_training_eligible(item)
    return item


def _config_candidates():
    """Returns candidate paths for the bundled/local n8n upload config."""
    paths = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            paths.append(Path(meipass) / "agent" / "sync" / "n8n_upload_config.json")
        exe_dir = Path(sys.executable).parent
        paths.append(exe_dir / "_internal" / "agent" / "sync" / "n8n_upload_config.json")
        paths.append(exe_dir / "n8n_upload_config.json")
    else:
        repo_root = Path(__file__).resolve().parents[3]
        paths.append(repo_root / "n8n" / "n8n_upload_config.json")
    return paths


def load_sync_config():
    """Loads webhook_url, auth_token, and upload_interval_s. Returns None if not configured."""
    cfg = {}
    for candidate in _config_candidates():
        try:
            if candidate.is_file():
                cfg = json.loads(candidate.read_text(encoding="utf-8"))
                break
        except (OSError, ValueError):
            continue

    url = (
        os.environ.get("GUARDIANX_N8N_WEBHOOK_URL")
        or cfg.get("webhook_url", "")
    ).strip()
    token = (
        os.environ.get("GUARDIANX_N8N_TOKEN")
        or cfg.get("auth_token", "")
    ).strip()
    if not url or "YOUR-N8N-DOMAIN" in url or not token:
        return None

    parsed = urllib.parse.urlparse(url)
    allow_local = bool(cfg.get("allow_insecure_local", False))
    if parsed.scheme != "https":
        if not (allow_local and parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1")):
            return None

    raw_interval = os.environ.get("GUARDIANX_UPLOAD_INTERVAL_S") or cfg.get(
        "upload_interval_s", DEFAULT_UPLOAD_INTERVAL_S
    )
    try:
        interval_s = max(60, int(raw_interval))
    except (TypeError, ValueError):
        interval_s = DEFAULT_UPLOAD_INTERVAL_S

    return {
        "webhook_url": url,
        "auth_token": token,
        "upload_interval_s": interval_s,
    }


def post_epoch_batch(url, token, device_id, epoch_dicts, timeout=20):
    """POSTs one batch of epoch dicts over HTTPS. Returns (status_code, response_dict)."""
    body = {
        "schema_version": SCHEMA_VERSION,
        "device_id": device_id,
        "client_version": CLIENT_VERSION,
        "sent_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "epochs": epoch_dicts,
    }
    raw = json.dumps(body).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": f"GuardianX/{CLIENT_VERSION}",
        "X-GuardianX-Token": token,
    }
    req = urllib.request.Request(url, data=raw, headers=headers, method="POST")
    ctx = ssl.create_default_context() if url.startswith("https://") else None
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        status = resp.status
        text = resp.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(text) if text.strip() else {}
        except ValueError:
            parsed = {}
        return status, parsed


class AutoUploadWorker:
    """Periodic daemon thread that syncs unsent epochs from the local sealed store."""

    def __init__(
        self,
        store,
        device_id,
        webhook_url,
        auth_token,
        consent_check,
        interval_s=DEFAULT_UPLOAD_INTERVAL_S,
        startup_delay_s=DEFAULT_STARTUP_DELAY_S,
        batch_size=DEFAULT_BATCH_SIZE,
    ):
        self._store = store
        self._device_id = device_id
        self._url = webhook_url
        self._token = auth_token
        self._consent_check = consent_check
        self._interval_s = max(60, int(interval_s))
        self._startup_delay_s = max(0, int(startup_delay_s))
        self._batch_size = max(1, int(batch_size))
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._upload_lock = threading.Lock()
        self._thread = None

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop, name="guardianx-sync", daemon=True
        )
        self._thread.start()
        notify.log(f"sync: auto-upload started interval_s={self._interval_s}")

    def trigger_now(self):
        """Wakes the worker thread to upload immediately without blocking the caller."""
        self._wake_event.set()

    def stop(self, flush=True, flush_timeout=8):
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
        if flush:
            try:
                self.upload_once(timeout=flush_timeout, max_batches=3)
            except Exception as exc:  # noqa: BLE001
                notify.log(f"sync: shutdown flush skipped error={type(exc).__name__}")

    def upload_once(self, timeout=20, max_batches=MAX_BATCHES_PER_PASS):
        """Drains pending upload candidates in batches. Returns total epochs marked sent."""
        if not self._upload_lock.acquire(blocking=False):
            return 0
        total_sent = 0
        try:
            if getattr(self._store, "_closed", False) or getattr(
                self._store, "upgrade_deferred", False
            ):
                return 0
            if not self._consent_check():
                return 0

            dev_id = self._store.get_client_state("device_id") or self._device_id
            for _ in range(max_batches):
                if getattr(self._store, "_closed", False):
                    break
                rows = self._store.select_upload_candidates(limit=self._batch_size)
                if not rows:
                    break
                payload = [_row_to_payload(r) for r in rows]
                status, _resp = post_epoch_batch(
                    self._url, self._token, dev_id, payload, timeout=timeout
                )
                if 200 <= status < 300:
                    for ep in payload:
                        self._store.mark_sent(ep["batch_id"])
                    total_sent += len(payload)
                else:
                    notify.log(f"sync: upload refused status={status}")
                    break
            if total_sent:
                notify.log(f"sync: uploaded epochs={total_sent}")
            return total_sent
        except urllib.error.HTTPError as exc:
            notify.log(f"sync: upload http_error code={exc.code}")
            return total_sent
        except Exception as exc:  # noqa: BLE001
            notify.log(f"sync: upload deferred error={type(exc).__name__}")
            return total_sent
        finally:
            self._upload_lock.release()

    def _run_loop(self):
        # Short initial delay so UI opens instantly before any network I/O.
        if self._startup_delay_s and self._stop_event.wait(self._startup_delay_s):
            return
        while not self._stop_event.is_set():
            self._wake_event.clear()
            self.upload_once()
            # Sleep until next 30-minute tick or an explicit wake/stop signal.
            self._wake_event.wait(self._interval_s)


def start_auto_upload(store, device_id, consent_check):
    """Creates and starts AutoUploadWorker if a valid sync config exists; otherwise returns None."""
    cfg = load_sync_config()
    if cfg is None:
        return None
    worker = AutoUploadWorker(
        store=store,
        device_id=device_id,
        webhook_url=cfg["webhook_url"],
        auth_token=cfg["auth_token"],
        consent_check=consent_check,
        interval_s=cfg["upload_interval_s"],
    )
    worker.start()
    return worker

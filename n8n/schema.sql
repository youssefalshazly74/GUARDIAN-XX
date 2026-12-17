-- GuardianX Stage 1 Telemetry Table for n8n + PostgreSQL / Supabase
-- Mirrors agent/src/buffer/sqlite_store.py and shared/feature_spec.yaml.
-- Idempotent on batch_id: retries never create duplicate rows.

CREATE TABLE IF NOT EXISTS guardianx_epochs (
    batch_id              TEXT PRIMARY KEY,
    device_id             TEXT NOT NULL,
    session_id            TEXT NOT NULL,
    client_version        TEXT,
    epoch_start_ms        DOUBLE PRECISION NOT NULL,
    epoch_end_ms          DOUBLE PRECISION NOT NULL,
    epoch_start_wall_ms   DOUBLE PRECISION,
    epoch_end_wall_ms     DOUBLE PRECISION,
    click_rate_single     DOUBLE PRECISION NOT NULL CHECK (click_rate_single >= 0),
    click_rate_double     DOUBLE PRECISION NOT NULL CHECK (click_rate_double >= 0),
    scroll_px_s           DOUBLE PRECISION NOT NULL CHECK (scroll_px_s >= 0),
    typing_wpm            DOUBLE PRECISION NOT NULL CHECK (typing_wpm BETWEEN 0 AND 220),
    typing_error_rate     DOUBLE PRECISION NOT NULL CHECK (typing_error_rate BETWEEN 0 AND 1),
    active_time_s         DOUBLE PRECISION NOT NULL CHECK (active_time_s >= 0),
    ram_pct               DOUBLE PRECISION          CHECK (ram_pct BETWEEN 0 AND 100),
    app_category          TEXT NOT NULL,
    app_state             TEXT NOT NULL CHECK (app_state IN ('active', 'idle')),
    keyboard_latency_ms   DOUBLE PRECISION          CHECK (keyboard_latency_ms >= 0),
    mouse_idle_s          DOUBLE PRECISION NOT NULL CHECK (mouse_idle_s >= 0),
    heatmap_grid          JSONB NOT NULL DEFAULT '{}'::jsonb,
    sensor_integrity_flag INTEGER NOT NULL DEFAULT 0,
    integrity_reasons     JSONB NOT NULL DEFAULT '[]'::jsonb,
    injected_event_count  INTEGER,
    clock_drift_ms        DOUBLE PRECISION,
    clock_flag            INTEGER,
    protected_pause_ms    DOUBLE PRECISION,
    settings_hash         TEXT,
    training_eligible     INTEGER NOT NULL DEFAULT 0 CHECK (training_eligible IN (0, 1)),
    received_at_utc       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_guardianx_epochs_device_time
    ON guardianx_epochs (device_id, epoch_start_wall_ms);

CREATE INDEX IF NOT EXISTS idx_guardianx_epochs_training
    ON guardianx_epochs (training_eligible, received_at_utc);

-- Clean view for ML training exports (excludes flagged / unknown-integrity epochs per BACKEND_HANDOFF §C.8)
CREATE OR REPLACE VIEW guardianx_training_epochs
WITH (security_invoker = true) AS
SELECT
    batch_id,
    device_id,
    session_id,
    to_timestamp(epoch_start_wall_ms / 1000.0) AT TIME ZONE 'UTC' AS epoch_start_utc,
    to_timestamp(epoch_end_wall_ms / 1000.0) AT TIME ZONE 'UTC' AS epoch_end_utc,
    click_rate_single,
    click_rate_double,
    scroll_px_s,
    typing_wpm,
    typing_error_rate,
    active_time_s,
    ram_pct,
    app_category,
    app_state,
    keyboard_latency_ms,
    mouse_idle_s,
    heatmap_grid,
    settings_hash,
    received_at_utc
FROM guardianx_epochs
WHERE training_eligible = 1
  AND sensor_integrity_flag = 0
  AND injected_event_count = 0
  AND clock_flag = 0
  AND protected_pause_ms = 0
  AND settings_hash IS NOT NULL;

-- Lock down public API access on Supabase (default-deny for anon/authenticated).
-- n8n connects via PostgreSQL (postgres / service_role), which bypasses RLS automatically.
ALTER TABLE guardianx_epochs ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON TABLE guardianx_epochs, guardianx_training_epochs FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON TABLE guardianx_epochs, guardianx_training_epochs FROM authenticated;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT USAGE ON SCHEMA public TO service_role;
        GRANT SELECT, INSERT, UPDATE ON TABLE public.guardianx_epochs TO service_role;
        GRANT SELECT ON TABLE public.guardianx_training_epochs TO service_role;
    END IF;
END $$;

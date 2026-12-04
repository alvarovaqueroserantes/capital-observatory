-- 1500 per-source operator settings (for example N-PORT collection depth).
-- Small key/value store; changing a setting never collects or activates anything.

CREATE TABLE IF NOT EXISTS source_setting (
    source_id text NOT NULL REFERENCES source_registry(source_id),
    key text NOT NULL,
    value text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (source_id, key)
);

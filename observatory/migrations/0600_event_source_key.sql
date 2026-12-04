-- 0600 idempotent promotion key for economic events. Promotion of an approved
-- observation writes exactly one event per source row, keyed on
-- source_id:accession:source_location:field_name, so a rerun never duplicates.
-- A plain unique index (not partial) is required for ON CONFLICT (source_key);
-- NULL keys remain allowed and distinct.

ALTER TABLE economic_event ADD COLUMN IF NOT EXISTS source_key text;

CREATE UNIQUE INDEX IF NOT EXISTS economic_event_source_key_idx
    ON economic_event(source_key);

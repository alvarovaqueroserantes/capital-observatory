-- 1400 local watchlist of identifiers to collect for a source. Research helper;
-- adding or removing an entry never activates a source and collects nothing by
-- itself (a separate, explicit refresh does the bounded collection).

CREATE TABLE IF NOT EXISTS source_watchlist (
    source_id text NOT NULL REFERENCES source_registry(source_id),
    scheme text NOT NULL,
    identifier text NOT NULL,
    label text,
    added_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (source_id, scheme, identifier)
);

CREATE INDEX IF NOT EXISTS source_watchlist_source_idx
    ON source_watchlist(source_id, added_at DESC);

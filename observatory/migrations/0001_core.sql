-- 0001 core evidence tables. Additive and idempotent: re-running on an existing
-- database must not destroy data. Never DROP or rewrite history here; append a
-- new numbered migration instead.

CREATE TABLE IF NOT EXISTS source_registry (
    source_id text PRIMARY KEY,
    name text NOT NULL,
    authority_url text NOT NULL,
    jurisdiction text NOT NULL,
    state text NOT NULL CHECK (state IN ('research','enabled','paused','blocked_by_terms')),
    access_method text,
    rights_storage text,
    rights_display text,
    rights_redistribution text,
    cadence text,
    rate_limit text,
    amendment_signal text,
    history_window text,
    scope_note text,
    cost_note text,
    gates jsonb NOT NULL DEFAULT '{}'::jsonb,
    updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE source_registry ADD COLUMN IF NOT EXISTS history_window text;
ALTER TABLE source_registry ADD COLUMN IF NOT EXISTS scope_note text;

CREATE TABLE IF NOT EXISTS ingestion_run (
    run_id bigserial PRIMARY KEY,
    source_id text NOT NULL REFERENCES source_registry(source_id),
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    status text NOT NULL CHECK (status IN ('running','success','failed','skipped')),
    watermark text,
    discovered_count integer NOT NULL DEFAULT 0,
    stored_count integer NOT NULL DEFAULT 0,
    error_text text,
    collector_version text NOT NULL
);

CREATE TABLE IF NOT EXISTS document (
    document_id bigserial PRIMARY KEY,
    source_id text NOT NULL REFERENCES source_registry(source_id),
    native_id text NOT NULL,
    canonical_url text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_id, native_id)
);

CREATE TABLE IF NOT EXISTS document_version (
    document_version_id bigserial PRIMARY KEY,
    document_id bigint NOT NULL REFERENCES document(document_id),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    content_type text NOT NULL,
    object_path text NOT NULL,
    retrieved_at timestamptz NOT NULL,
    first_observed_at timestamptz NOT NULL DEFAULT now(),
    ingested_at timestamptz NOT NULL DEFAULT now(),
    filed_at timestamptz,
    filed_time_precision text NOT NULL DEFAULT 'unknown',
    public_at timestamptz,
    public_time_precision text NOT NULL DEFAULT 'unknown',
    period_end_at timestamptz,
    period_end_precision text NOT NULL DEFAULT 'unknown',
    supersedes_version_id bigint REFERENCES document_version(document_version_id),
    parser_version text,
    UNIQUE (document_id, sha256)
);

ALTER TABLE document_version ADD COLUMN IF NOT EXISTS first_observed_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE document_version ADD COLUMN IF NOT EXISTS ingested_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE document_version ADD COLUMN IF NOT EXISTS filed_time_precision text NOT NULL DEFAULT 'unknown';
ALTER TABLE document_version ADD COLUMN IF NOT EXISTS period_end_precision text NOT NULL DEFAULT 'unknown';

CREATE TABLE IF NOT EXISTS observation (
    observation_id bigserial PRIMARY KEY,
    document_version_id bigint NOT NULL REFERENCES document_version(document_version_id),
    source_location text NOT NULL,
    field_name text NOT NULL,
    literal_value text,
    parsed_value jsonb,
    confidence numeric(4,3),
    parser_version text NOT NULL,
    error_flags text[] NOT NULL DEFAULT '{}',
    UNIQUE (document_version_id, source_location, field_name, parser_version)
);

CREATE TABLE IF NOT EXISTS entity (
    entity_id bigserial PRIMARY KEY,
    canonical_name text,
    entity_type text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS entity_identifier (
    entity_id bigint NOT NULL REFERENCES entity(entity_id),
    scheme text NOT NULL,
    identifier text NOT NULL,
    valid_from date,
    valid_to date,
    evidence_version_id bigint REFERENCES document_version(document_version_id),
    PRIMARY KEY (scheme, identifier, entity_id)
);

CREATE TABLE IF NOT EXISTS entity_link (
    entity_link_id bigserial PRIMARY KEY,
    subject_entity_id bigint NOT NULL REFERENCES entity(entity_id),
    object_entity_id bigint NOT NULL REFERENCES entity(entity_id),
    relation_type text NOT NULL,
    valid_from date,
    valid_to date,
    evidence_version_id bigint NOT NULL REFERENCES document_version(document_version_id),
    review_status text NOT NULL DEFAULT 'pending'
);

CREATE TABLE IF NOT EXISTS economic_event (
    event_id bigserial PRIMARY KEY,
    event_kind text NOT NULL,
    subject_entity_id bigint REFERENCES entity(entity_id),
    issuer_entity_id bigint REFERENCES entity(entity_id),
    instrument_id text,
    economic_at timestamptz,
    period_end_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS event_version (
    event_version_id bigserial PRIMARY KEY,
    event_id bigint NOT NULL REFERENCES economic_event(event_id),
    version_number integer NOT NULL,
    reason text NOT NULL,
    facts jsonb NOT NULL,
    available_at timestamptz,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    superseded_at timestamptz,
    review_status text NOT NULL DEFAULT 'pending',
    UNIQUE (event_id, version_number)
);

CREATE TABLE IF NOT EXISTS event_evidence (
    event_version_id bigint NOT NULL REFERENCES event_version(event_version_id),
    observation_id bigint NOT NULL REFERENCES observation(observation_id),
    role text NOT NULL,
    PRIMARY KEY (event_version_id, observation_id)
);

CREATE TABLE IF NOT EXISTS claim (
    claim_id bigserial PRIMARY KEY,
    claim_text text NOT NULL,
    as_of_at timestamptz NOT NULL,
    limitations text,
    review_status text NOT NULL DEFAULT 'draft',
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS claim_evidence (
    claim_id bigint NOT NULL REFERENCES claim(claim_id),
    observation_id bigint NOT NULL REFERENCES observation(observation_id),
    role text NOT NULL,
    PRIMARY KEY (claim_id, observation_id)
);

CREATE TABLE IF NOT EXISTS source_status (
    source_id text PRIMARY KEY REFERENCES source_registry(source_id),
    last_success_at timestamptz,
    last_checked_at timestamptz,
    last_publication_at timestamptz,
    status text NOT NULL DEFAULT 'unverified',
    incident text
);

CREATE INDEX IF NOT EXISTS document_version_public_idx ON document_version(public_at);
CREATE INDEX IF NOT EXISTS event_version_available_idx ON event_version(available_at);
CREATE INDEX IF NOT EXISTS observation_document_idx ON observation(document_version_id);

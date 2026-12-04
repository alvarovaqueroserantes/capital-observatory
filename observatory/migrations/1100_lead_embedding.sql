-- 1100 store discovery-lead embeddings for semantic / cross-lingual retrieval.

CREATE TABLE IF NOT EXISTS lead_embedding (
    lead_id bigint NOT NULL REFERENCES discovery_lead(lead_id),
    model text NOT NULL,
    dim integer NOT NULL,
    vector real[] NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (lead_id, model)
);

-- 1000 lead clustering (independent origins) and lead-to-entity links.

ALTER TABLE discovery_lead ADD COLUMN IF NOT EXISTS cluster_id bigint;
ALTER TABLE discovery_lead ADD COLUMN IF NOT EXISTS is_origin boolean;

CREATE INDEX IF NOT EXISTS discovery_lead_cluster_idx ON discovery_lead(cluster_id);

CREATE TABLE IF NOT EXISTS discovery_lead_entity (
    lead_id bigint NOT NULL REFERENCES discovery_lead(lead_id),
    entity_id bigint NOT NULL REFERENCES entity(entity_id),
    match_type text NOT NULL,
    confidence numeric(4,3) NOT NULL,
    PRIMARY KEY (lead_id, entity_id, match_type)
);

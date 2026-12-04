-- 0800 make relation extraction idempotent: one link per
-- (subject, object, relation_type, evidence version).

CREATE UNIQUE INDEX IF NOT EXISTS entity_link_unique_idx
    ON entity_link(subject_entity_id, object_entity_id, relation_type, evidence_version_id);
